#!/usr/bin/env python3
"""Контурная карта SVG из GeoJSON (например, Natural Earth)."""
import argparse
import json
import math
import sys
import urllib.request
from html import escape
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import ROOT, read_json, run

BASE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
LAYERS = {
    "countries": "ne_110m_admin_0_countries.geojson",
    "land": "ne_110m_land.geojson",
    "rivers": "ne_110m_rivers_lake_centerlines.geojson",
}
CACHE = ROOT / "cache" / "maps"


def bundled_dir():
    return Path(__file__).resolve().parent / "data"


def download(layer, refresh=False):
    target = CACHE / LAYERS[layer]
    if target.exists() and not refresh:
        return target
    CACHE.mkdir(parents=True, exist_ok=True)
    url = BASE + LAYERS[layer]
    req = urllib.request.Request(url, headers={"User-Agent": "TeacherAgentStarter/1.0 (educational use)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(20_000_001)
    if len(data) > 20_000_000:
        raise ValueError("Файл карты слишком большой")
    obj = json.loads(data.decode("utf-8"))
    if obj.get("type") not in ("FeatureCollection",):
        raise ValueError("Сервер вернул не GeoJSON FeatureCollection")
    target.write_bytes(data)
    return target


def get_layer(layer, offline):
    cached = CACHE / LAYERS[layer]
    bundled = bundled_dir() / LAYERS[layer]
    if bundled.exists():
        return bundled
    if cached.exists():
        return cached
    if offline:
        raise ValueError(f"Нет локального слоя {layer}")
    return download(layer)


def features(path):
    d = read_json(path)
    if d.get("type") == "FeatureCollection":
        return d.get("features", [])
    if d.get("type") == "Feature":
        return [d]
    raise ValueError(f"Ожидается GeoJSON: {path}")


def country_id(props):
    return [str(props.get(k, "")).strip().casefold() for k in ("ADMIN", "NAME", "NAME_RU", "ADM0_A3", "ISO_A3", "name")]


def clip_polygon(coords, bbox):
    """Отсечение многоугольника прямоугольником карты."""
    w, s, e, n = bbox
    pts = [(float(c[0]), float(c[1])) for c in coords]
    edges = [
        (lambda p: p[0] >= w, 0, w),
        (lambda p: p[0] <= e, 0, e),
        (lambda p: p[1] >= s, 1, s),
        (lambda p: p[1] <= n, 1, n),
    ]
    for inside, axis, value in edges:
        if not pts:
            break
        result = []
        prev = pts[-1]
        for cur in pts:
            cin, pin = inside(cur), inside(prev)
            if cin != pin:
                t = (value - prev[axis]) / (cur[axis] - prev[axis])
                inter = [prev[0] + t*(cur[0]-prev[0]), prev[1] + t*(cur[1]-prev[1])]
                inter[axis] = value
                result.append(tuple(inter))
            if cin:
                result.append(cur)
            prev = cur
        pts = result
    return pts


def clip_segment(a, b, bbox):
    w, s, e, n = bbox
    x0, y0 = float(a[0]), float(a[1])
    dx, dy = float(b[0])-x0, float(b[1])-y0
    lo, hi = 0.0, 1.0
    for p, q in ((-dx,x0-w),(dx,e-x0),(-dy,y0-s),(dy,n-y0)):
        if p == 0:
            if q < 0:
                return None
        else:
            t = q/p
            if p < 0:
                lo = max(lo,t)
            else:
                hi = min(hi,t)
            if lo > hi:
                return None
    return (x0+lo*dx,y0+lo*dy), (x0+hi*dx,y0+hi*dy)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="скачать слой Natural Earth в cache/maps")
    f.add_argument("--layer", choices=sorted(LAYERS), default="countries")
    f.add_argument("--refresh", action="store_true")

    m = sub.add_parser("render", help="нарисовать карту")
    m.add_argument("--out", required=True, help="выходной SVG")
    m.add_argument("--title", default="Контурная карта")
    m.add_argument("--bbox", nargs=4, type=float, default=[-180, -60, 180, 85],
                   metavar=("WEST", "SOUTH", "EAST", "NORTH"), help="запад, юг, восток, север; градусы")
    m.add_argument("--layer", choices=["countries", "land"], default="countries",
                   help="countries — с границами стран; land — только контуры суши")
    m.add_argument("--geojson", help="свой локальный GeoJSON в координатах WGS84; вместо Natural Earth")
    m.add_argument("--attribution", help="подпись источника для своего GeoJSON")
    m.add_argument("--rivers", action="store_true", help="добавить крупные реки Natural Earth")
    m.add_argument("--highlight", action="append", default=[], help="страна: название по-русски, по-английски или код ISO")
    m.add_argument("--labels", action="store_true", help="подписать страны")
    m.add_argument("--annotations", help="JSON с точками, стрелками и историческими областями")
    m.add_argument("--offline", action="store_true", help="не обращаться к интернету")
    a = p.parse_args()

    if a.cmd == "fetch":
        try:
            print(download(a.layer, a.refresh))
        except Exception as e:
            raise ValueError(f"Не удалось скачать карту: {e}. Используйте встроенные данные с --offline.")
        return

    w, s, e, n = a.bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValueError("Нужны границы: -180 ≤ запад < восток ≤ 180, -90 ≤ юг < север ≤ 90")
    if a.geojson and not a.attribution:
        raise ValueError("Для своего GeoJSON укажите --attribution с источником и лицензией")

    source = Path(a.geojson) if a.geojson else get_layer(a.layer, a.offline)
    base = features(source)
    ann = read_json(a.annotations) if a.annotations else {}

    width = 1000
    k = max(0.15, math.cos(math.radians((s + n) / 2)))
    top, bottom = 55, 45
    height_map = width * (n - s) / ((e - w) * k)
    if height_map > 1200:
        raise ValueError("Область слишком вытянута по вертикали; расширьте её по долготе")
    height = top + height_map + bottom

    def xy(lon, lat):
        return ((lon - w) / (e - w) * width, top + (n - lat) / (n - s) * height_map)

    def line(coords, close=False):
        if not coords:
            return ""
        # Разрываем линии, пересекающие линию перемены дат.
        chunks, chunk = [], []
        prev = None
        for c in coords:
            lon, lat = float(c[0]), float(c[1])
            if prev is not None and abs(lon-prev) > 180:
                chunks.append(chunk)
                chunk = []
            chunk.append((lon,lat))
            prev = lon
        chunks.append(chunk)
        out = []
        if close:
            for chunk in chunks:
                pts = clip_polygon(chunk, a.bbox)
                if len(pts) >= 3:
                    out.append("".join(
                        f"{'M' if i == 0 else 'L'}{xy(*c)[0]:.1f},{xy(*c)[1]:.1f}"
                        for i,c in enumerate(pts)) + "Z")
        else:
            last = None
            for chunk in chunks:
                last = None
                for c1,c2 in zip(chunk,chunk[1:]):
                    seg = clip_segment(c1,c2,a.bbox)
                    if seg is None:
                        last = None
                        continue
                    p1,p2=seg
                    if last != p1:
                        x,y=xy(*p1)
                        out.append(f"M{x:.1f},{y:.1f}")
                    x,y=xy(*p2)
                    out.append(f"L{x:.1f},{y:.1f}")
                    last=p2
        return "".join(out)

    def path_of(g):
        if not g:
            return "", "none"
        t, c = g.get("type"), g.get("coordinates", [])
        if t == "Polygon":
            return "".join(line(r, True) for r in c), "area"
        if t == "MultiPolygon":
            return "".join(line(r, True) for poly in c for r in poly), "area"
        if t == "LineString":
            return line(c), "line"
        if t == "MultiLineString":
            return "".join(line(r) for r in c), "line"
        if t == "Point":
            x, y = xy(c[0], c[1])
            return f"M{x-3:.1f},{y:.1f}a3,3 0 1,0 6,0a3,3 0 1,0 -6,0", "area"
        return "", "none"

    highlights = {h.strip().casefold() for h in a.highlight}
    found = set()
    body = []
    labels = []

    # Градусная сетка.
    step = 30 if e - w > 120 else 10 if e - w > 35 else 5 if e - w > 12 else 1
    lon = math.ceil(w / step) * step
    while lon <= e:
        x, _ = xy(lon, 0)
        body.append(f'<path d="M{x:.1f},{top}V{top+height_map:.1f}" stroke="#ddd" stroke-width=".7"/>')
        lon += step
    lat = math.ceil(s / step) * step
    while lat <= n:
        _, y = xy(0, lat)
        body.append(f'<path d="M0,{y:.1f}H{width}" stroke="#ddd" stroke-width=".7"/>')
        lat += step

    for ft in base:
        props = ft.get("properties") or {}
        d, kind = path_of(ft.get("geometry"))
        if not d:
            continue
        matches = highlights.intersection(country_id(props))
        found.update(matches)
        fill = "url(#hatch)" if matches else "#fff"
        if kind == "line":
            body.append(f'<path d="{d}" fill="none" stroke="#333" stroke-width="1.2"/>')
        else:
            body.append(f'<path d="{d}" fill="{fill}" fill-rule="evenodd" stroke="#222" stroke-width=".9" stroke-linejoin="round"/>')
        if a.labels:
            lx, ly = props.get("LABEL_X"), props.get("LABEL_Y")
            name = props.get("NAME_RU") or props.get("NAME") or props.get("name")
            if lx is not None and ly is not None and name and w <= lx <= e and s <= ly <= n:
                x, y = xy(lx, ly)
                labels.append(f'<text x="{x:.1f}" y="{y:.1f}" class="small" text-anchor="middle">{escape(str(name))}</text>')

    missing = highlights - found
    if missing:
        raise ValueError("Не найдены страны: " + ", ".join(sorted(missing)))

    if a.rivers:
        for ft in features(get_layer("rivers", a.offline)):
            d, _ = path_of(ft.get("geometry"))
            if d:
                body.append(f'<path d="{d}" fill="none" stroke="#555" stroke-width="1.3"/>')

    def inside(lon, lat):
        if not (w <= lon <= e and s <= lat <= n):
            raise ValueError(f"Точка {lon}, {lat} находится за границами карты")

    for area in ann.get("areas", []):
        pts = area["points"]
        if len(pts) < 3:
            raise ValueError("Для области нужны хотя бы три точки")
        for pt in pts:
            inside(*pt)
        d = line(pts, True)
        body.append(f'<path d="{d}" fill="url(#hatch)" fill-opacity=".65" stroke="#111" stroke-width="2" stroke-dasharray="8 4"/>')
        if area.get("label"):
            x = sum(xy(*pt)[0] for pt in pts) / len(pts)
            y = sum(xy(*pt)[1] for pt in pts) / len(pts)
            labels.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle">{escape(str(area["label"]))}</text>')

    for arrow in ann.get("arrows", []):
        pts = arrow["points"]
        if len(pts) < 2:
            raise ValueError("Для стрелки нужны хотя бы две точки")
        for pt in pts:
            inside(*pt)
        body.append(f'<path d="{line(pts)}" fill="none" stroke="#111" stroke-width="2.5" marker-end="url(#arrow)"/>')
        if arrow.get("label"):
            mid = pts[len(pts)//2]
            x, y = xy(*mid)
            labels.append(f'<text x="{x+8:.1f}" y="{y-8:.1f}">{escape(str(arrow["label"]))}</text>')

    for pt in ann.get("points", []):
        lon, lat = float(pt["lon"]), float(pt["lat"])
        inside(lon, lat)
        x, y = xy(lon, lat)
        dx, dy = pt.get("dx", 10), pt.get("dy", -10)
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="#111" stroke="#fff" stroke-width="1"/>')
        labels.append(f'<text x="{x+dx:.1f}" y="{y+dy:.1f}">{escape(str(pt["label"]))}</text>')

    attribution = a.attribution or "Источник: Natural Earth (public domain)."
    if not a.attribution and (a.layer == "countries" or highlights):
        attribution += " Современные границы; спорные территории сверьте с атласом."
    note = ann.get("note")
    notes = [attribution] + ([note] if note else [])
    height += 20 * (len(notes) - 1)
    footer = []
    for i, text in enumerate(notes):
        footer.append(f'<text x="12" y="{top+height_map+27+i*20:.1f}" class="credit">{escape(str(text))}</text>')

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height:.0f}" viewBox="0 0 {width} {height:.0f}">
<title>{escape(a.title)}</title>
<defs>
<clipPath id="clip"><rect x="0" y="{top}" width="{width}" height="{height_map:.1f}"/></clipPath>
<pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="7" fill="#fff"/><line x1="0" y1="0" x2="0" y2="7" stroke="#777" stroke-width="2"/></pattern>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="#111"/></marker>
<style>text{{font-family:"DejaVu Sans","Liberation Sans",Arial,sans-serif;font-size:24px;fill:#111}}.small{{font-size:12px}}.credit{{font-size:14px;stroke:none}}</style>
</defs>
<rect width="100%" height="100%" fill="#fff"/>
<text x="12" y="35" style="font-size:26px;font-weight:bold">{escape(a.title)}</text>
<g clip-path="url(#clip)"><rect x="0" y="{top}" width="{width}" height="{height_map:.1f}" fill="#f4f4f4"/>
{''.join(body)}
{''.join(labels)}
</g>
<rect x="0" y="{top}" width="{width}" height="{height_map:.1f}" fill="none" stroke="#333"/>
<text x="985" y="35" text-anchor="end" class="small">Север — вверху</text>
{''.join(footer)}
</svg>
"""
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(out.resolve())


if __name__ == "__main__":
    run(main)
