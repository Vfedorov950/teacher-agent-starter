# -*- coding: utf-8 -*-
"""Мост между движками листов и навыком geometry-figures.

Чертёж описывается в спеке именем фигуры и параметрами:

    {"text": "Проведи медиану из вершины B.", "figure": "triangle-median",
     "params": {"vertex": "B"}, "draw_h_mm": 32}

Здесь он собирается через TikZ, кэшируется и отдаётся движку как PNG
(ReportLab) или как inline-SVG (HTML).
"""

from __future__ import annotations

import copy
import hashlib
import html
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path

_RENDERER = None
CACHE = Path(tempfile.gettempdir()) / "geofig-cache"


def _find_renderer():
    here = Path(__file__).resolve()
    cands = []
    env = os.environ.get("CHERRY_STUDIO_SKILLS_DIR")
    if env:
        cands.append(Path(env) / "geometry-figures" / "scripts" / "render_figure.py")
    cands += [
        here.parent.parent / "geometry-figures" / "render_figure.py",
        here.parent.parent.parent / "geometry-figures" / "scripts" / "render_figure.py",
        Path.home() / "AppData/Roaming/CherryStudio/Data/Skills/geometry-figures"
        / "scripts" / "render_figure.py",
    ]
    for c in cands:
        if c.exists():
            return c
    return None


def renderer():
    global _RENDERER
    if _RENDERER is not None:
        return _RENDERER
    path = _find_renderer()
    if path is None:
        raise RuntimeError(
            "Не найден навык geometry-figures (scripts/render_figure.py).\n"
            "Он нужен для блоков \"drawings\". Поставьте его рядом с worksheet-maker "
            "или уберите чертежи из спеки.")
    spec = importlib.util.spec_from_file_location("render_figure", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _RENDERER = mod
    return mod


def figure_of(item):
    """Имя фигуры и параметры из элемента спеки."""
    if isinstance(item, str):
        return item, {}
    name = item.get("figure") or item.get("drawing") or item.get("name")
    return name, item.get("params", {}) or {}


def is_image(item):
    return isinstance(item, dict) and bool(item.get("image") or item.get("image_url"))


def _sniff_svg(p):
    head = p.read_bytes()[:400].lstrip()
    return head.startswith(b"<?xml") or head.startswith(b"<svg") or b"<svg" in head


def image_asset(item):
    """Готовая картинка (чертёж из банка заданий) вместо фигуры TikZ.

    Сайт отдаёт чертежи в SVG, даже если ссылка выглядит как картинка.
    Для HTML берём вектор, для PDF — растеризуем через PyMuPDF.
    """
    path = item.get("image")
    if not path:
        raise ValueError("внешняя картинка по ссылке не скачана: %r" % (item.get("image_url"),))
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError("нет файла картинки: %s" % p)
    w_mm = float(item.get("img_w_mm", 60))
    ratio = 1.0
    png_path, svg_path = p, None
    if _sniff_svg(p):
        svg_path = str(p)
        key = hashlib.sha1(str(p.resolve()).encode("utf-8")).hexdigest()[:12]
        CACHE.mkdir(parents=True, exist_ok=True)
        png_path = CACHE / ("%s-%s.png" % (p.stem, key))
        try:
            import fitz
            doc = fitz.open(str(p))
            page = doc[0]
            if page.rect.width > 0:
                ratio = page.rect.height / page.rect.width
            if not png_path.exists():
                page.get_pixmap(dpi=400, alpha=True).save(str(png_path))
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("не удалось разобрать SVG %s: %s" % (p, e))
    else:
        try:
            from PIL import Image
            with Image.open(p) as im:
                ratio = im.size[1] / float(im.size[0])
        except Exception:
            pass
    return {"name": "image", "png": str(png_path), "svg": svg_path,
            "w_mm": round(w_mm, 2), "h_mm": round(w_mm * ratio, 2), "image": True}



TIKZ_TO_SVG = {
    "triangle": {"kind": "triangle"},
    "triangle-median": {"kind": "triangle", "median": "C"},
    "triangle-altitude": {"kind": "triangle", "altitude": "C"},
    "triangle-bisector": {"kind": "triangle", "bisector": "C"},
    "triangle-isosceles": {"kind": "triangle", "sides": [5, 5, 6], "ticks": {"AC": 1, "BC": 1}},
    "right-triangle": {"kind": "right-triangle"},
    "circle-terms": {"kind": "circle", "chord": [200, 250], "radius_point": "", "chord_labels": ["A", "B"]},
    "parallel-secant": {"kind": "parallel"},
    "parallelogram": {"kind": "parallelogram", "diagonals": True},
    "trapezoid": {"kind": "trapezoid", "midline": True, "height": True},
    "midline": {"kind": "triangle", "midline": "AB"},
}


def _as_dict(labels, defaults):
    if isinstance(labels, dict):
        return dict(labels)
    if isinstance(labels, (list, tuple)):
        return dict(zip(defaults, labels))
    return {}


def fallback_spec(name, params):
    """Перевести параметры TikZ в поля запасного SVG, сохранив подписи."""
    import geometry
    p = copy.deepcopy(dict(params or {}))
    if p.get("fallback"):
        spec = copy.deepcopy(dict(p["fallback"]))
        kind = spec.get("kind")
        defaults = "ABCD" if kind in ("parallelogram", "trapezoid") else "ABC"
        labels = p.get("labels")
        if kind in ("triangle", "right-triangle", "parallelogram", "trapezoid") and isinstance(labels, (list, dict)):
            merged = _as_dict(labels, defaults)
            merged.update(_as_dict(spec.get("labels"), defaults))
            spec["labels"] = merged
        elif kind == "circle" and isinstance(labels, dict):
            renamed = dict(labels)
            renamed.update(spec.get("rename") or {})
            spec["rename"] = renamed
        for key in ("center_label", "chord_labels", "diameter_labels", "radius_label", "midpoint_labels", "rename"):
            if key in p:
                spec.setdefault(key, p[key])
        if name in ("triangle-median", "triangle-altitude", "triangle-bisector") and "vertex" in p:
            feature = name.split("-")[1]
            # В явном запасном чертеже поля median/altitude/bisector имеют приоритет.
            if feature not in spec:
                spec[feature] = _canonical_vertex(p, p["vertex"])
        return spec

    if name in TIKZ_TO_SVG:
        spec = copy.deepcopy(TIKZ_TO_SVG[name])
        kind = spec["kind"]
        labels = p.get("labels")
        if kind in ("triangle", "right-triangle", "parallelogram", "trapezoid"):
            defaults = "ABCD" if kind in ("parallelogram", "trapezoid") else "ABC"
            if isinstance(labels, (list, dict)):
                spec["labels"] = _as_dict(labels, defaults)
            vertices = p.get("vertices")
            if vertices:
                spec["vertices"] = (dict(zip(defaults, vertices))
                                    if isinstance(vertices, (list, tuple)) else vertices)
        if name in ("triangle-median", "triangle-altitude", "triangle-bisector"):
            feature = name.split("-")[1]
            if "vertex" in p:
                spec[feature] = _canonical_vertex(p, p["vertex"])
            if not p.get("show", True):
                spec.pop(feature, None)
        if name == "triangle-isosceles":
            spec["vertices"] = {"A": [-4.5, 0], "B": [4.5, 0], "C": [0, 6.5]}
            spec.pop("sides", None)
            spec["angles"] = {"A": True, "B": True}
        if isinstance(p.get("ticks"), list) and kind == "triangle":
            ticks = dict(spec.get("ticks") or {})
            for i, j, n in p["ticks"]:
                ticks["ABC"[i] + "ABC"[j]] = n
            spec["ticks"] = ticks
        elif isinstance(p.get("ticks"), dict):
            spec["ticks"] = p["ticks"]

        if name == "right-triangle":
            if p.get("sides", True):
                ns = p.get("names", ["a", "b", "c"])
                spec["side_labels"] = dict(zip(("AB", "AC", "BC"), ns))
        elif name == "circle-terms":
            spec.update({
                "chord": [162, 228],
                "radius_angle": 28,
                "radius_point": "",
                "chord_labels": p.get("chord_labels", ["A", "B"]),
                "center_label": p.get("center_label", "O"),
                "diameter": p.get("diameter", True),
                "radius": p.get("radius", True),
                "diameter_labels": p.get("diameter_labels", ["M", "N"]),
                "radius_label": p.get("radius_label", "R"),
            })
            if isinstance(p.get("center"), str):
                spec["center_label"] = p.get("center_label", p["center"])
            if not p.get("chord", True):
                spec["chord"] = False
            if isinstance(labels, list):
                if len(labels) > 3:
                    raise ValueError("circle-terms: labels — [конец хорды, конец хорды, центр] или объект")
                for i, v in enumerate(labels):
                    if i < 2:
                        spec["chord_labels"][i] = v
                    else:
                        spec["center_label"] = v
            elif isinstance(labels, dict):
                spec["labels"] = labels
        elif name == "parallel-secant":
            for k in ("names", "mark", "degrees"):
                if k in p:
                    spec[k] = p[k]
            if "numbered" in p:
                spec["numbers"] = p["numbered"]
        elif name in ("parallelogram", "trapezoid"):
            for k in ("diagonals", "midline", "height"):
                if k in p:
                    spec[k] = p[k]
        elif name == "midline":
            spec["midpoint_labels"] = p.get("midpoint_labels", ["M", "N"])

        for k in ("rename", "median_label", "altitude_label", "bisector_label"):
            if k in p:
                spec[k] = p[k]
        if p.get("show_letters") is False and "triangle" == kind:
            spec["labels"] = {k: "" for k in "ABC"}
        return spec

    if isinstance(name, str) and name in getattr(geometry, "FIG_KINDS", {}):
        spec = dict(p)
        spec["kind"] = name
        return spec
    raise RuntimeError("для фигуры «%s» нужен Tectonic, запасного SVG нет; "
                       "агент может скачать Tectonic: render_figure.py fetch-tectonic" % name)


def _canonical_vertex(p, v):
    names = _as_dict(p.get("labels"), "ABC")
    names = {k: names.get(k, k) for k in "ABC"}
    for k, label in names.items():
        if label == v:
            return k
    if isinstance(v, str) and v in ("A", "B", "C"):
        return v
    raise ValueError("Вершины %r нет в треугольнике" % (v,))


def svg_text_labels(txt):
    out = []
    for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", txt, flags=re.S):
        attr = re.search(r'\bdata-label="([^"]*)"', m.group(1))
        value = attr.group(1) if attr else re.sub(r"<[^>]+>", "", m.group(2))
        out.append(html.unescape(value))
    return out


def fallback_svg(name, params, svg_path):
    """Простой чертёж чистым SVG (geometry.py): без LaTeX и без интернета."""
    skill = Path(__file__).resolve().parent.parent / "geometry-figures"
    if str(skill) not in sys.path:
        sys.path.insert(0, str(skill))
    import geometry
    if isinstance(params, dict) and params.get("_svg_spec"):
        spec = copy.deepcopy(params["_svg_spec"])
    else:
        spec = fallback_spec(name, params)
    geometry.draw_spec(spec, svg_path)
    txt = Path(svg_path).read_text(encoding="utf-8")
    m = re.search(r'width="([\d.]+)mm"\s+height="([\d.]+)mm"', txt)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (60.0, 45.0)
    return {"name": name, "w_mm": w, "h_mm": h, "png": None, "svg": str(svg_path),
            "engine": "svg", "labels": svg_text_labels(txt)}


def asset(item, cell_mm=5.0):
    """Собрать (или взять из кэша) чертёж. Возвращает dict с png/svg и размерами."""
    if is_image(item):
        return image_asset(item)
    name, params = figure_of(item)
    if not name:
        raise ValueError("У элемента блока drawings нет поля \"figure\": %r" % (item,))
    mod = renderer()
    here = Path(__file__).resolve()
    sources = [here, Path(mod.__file__), here.parent.parent / "geometry-figures" / "geometry.py"]
    digest = hashlib.sha1()
    for source in sources:
        if source.is_file():
            digest.update(source.read_bytes())
    key = hashlib.sha1(
        json.dumps([name, params, cell_mm, bool(mod.find_tectonic()), digest.hexdigest()],
                   sort_keys=True, ensure_ascii=False)
        .encode("utf-8")).hexdigest()[:16]
    out = CACHE / ("%s-%s" % (name, key))
    png, svg = Path(str(out) + ".png"), Path(str(out) + ".svg")
    meta = Path(str(out) + ".json")
    if meta.exists() and svg.exists():
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            info = {}
        if "labels" in info and (info.get("engine") == "svg" or png.exists()):
            return info
    CACHE.mkdir(parents=True, exist_ok=True)
    info = None
    svg_only = isinstance(params, dict) and bool(params.get("_svg_spec"))
    if not svg_only and mod.find_tectonic():
        try:
            res = mod.render(name, params, str(out), dpi=600, unit_mm=cell_mm)
            info = {"name": name, "w_mm": res["w_mm"], "h_mm": res["h_mm"],
                    "png": str(png), "svg": str(svg) if svg.exists() else None,
                    "engine": "tikz",
                    "labels": mod.tikz_labels(mod.tikz_source(name, params, cell_mm))}
        except Exception as e:  # noqa: BLE001
            sys.stderr.write("  TikZ-чертёж %s не собрался (%s); запасной SVG.\n" % (name, e))
    elif not svg_only:
        sys.stderr.write("  Tectonic не найден: чертёж %s собран запасным SVG. "
                         "Для TikZ агент может скачать Tectonic: render_figure.py fetch-tectonic.\n" % name)
    if info is None:
        info = fallback_svg(name, params, svg)
    meta.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def fit(info, max_w_mm, max_h_mm):
    """Вписать чертёж в рамку с сохранением пропорций. Возвращает (w, h) в мм."""
    w, h = float(info["w_mm"] or 1.0), float(info["h_mm"] or 1.0)
    k = min(max_w_mm / w, max_h_mm / h)
    k = min(k, 3.0)  # мелкий чертёж не растягиваем больше чем втрое
    return w * k, h * k


_SVG_ROOT = re.compile(r"<svg\b[^>]*>", re.I)


def inline_image(info, height_mm):
    """Картинка банка заданий — встроенной в HTML, без внешних файлов."""
    import base64
    src = info.get("svg") or info["png"]
    p = Path(src)
    if info.get("svg"):  # вектор из банка заданий лежит в файле с "чужим" расширением
        mime = 'image/svg+xml'
    else:
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                '.gif': 'image/gif', '.webp': 'image/webp'}.get(p.suffix.lower(),
                                                               'image/png')
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return ('<img src="data:%s;base64,%s" style="height:%.1fmm;width:auto;'
            'display:block;margin:0 auto" alt="">' % (mime, data, height_mm))


import itertools
_SVG_COUNTER = itertools.count(1)
_ID_RE = re.compile(r"""(?<![\w:-])id\s*=\s*(["'])(.*?)\1""")


def unique_svg_ids(txt):
    """У каждого встроенного SVG свои id: иначе браузер берёт буквы из другого чертежа."""
    prefix = "fig%d-" % next(_SVG_COUNTER)
    ids = {m.group(2) for m in _ID_RE.finditer(txt)}
    if not ids:
        return txt

    def rename_id(m):
        return "id=" + m.group(1) + prefix + m.group(2) + m.group(1)

    def rename_href(m):
        target = m.group(3)
        if target not in ids:
            return m.group(0)
        return m.group(1) + m.group(2) + "#" + prefix + target + m.group(2)

    def rename_url(m):
        target = m.group(2)
        if target not in ids:
            return m.group(0)
        return "url(" + m.group(1) + "#" + prefix + target + m.group(1) + ")"

    txt = _ID_RE.sub(rename_id, txt)
    txt = re.sub(r"""((?:xlink:)?href\s*=\s*)(["'])#(.*?)\2""", rename_href, txt)
    txt = re.sub(r"""url\(\s*(["']?)#([^)"']+)\1\s*\)""", rename_url, txt)
    return txt


def inline_svg(info, height_mm, extra_style=""):
    """SVG-разметка чертежа для вставки прямо в HTML-лист."""
    if not info.get("svg"):
        return ""
    txt = Path(info["svg"]).read_text(encoding="utf-8")
    txt = re.sub(r"<\?xml.*?\?>", "", txt, flags=re.S)
    txt = re.sub(r"<!--.*?-->", "", txt, flags=re.S)
    txt = re.sub(r"<!DOCTYPE[^>]*>", "", txt, flags=re.S)
    m = _SVG_ROOT.search(txt)
    if not m:
        return ""
    tag = m.group(0)
    vb = re.search(r"viewBox\s*=\s*[\"']([^\"']+)[\"']", tag)
    view = vb.group(1) if vb else "0 0 100 100"
    attrs = ""
    if "labels" in info:
        attrs += ' data-labels="%s"' % html.escape(json.dumps(info["labels"], ensure_ascii=False), quote=True)
    if info.get("engine"):
        attrs += ' data-engine="%s"' % html.escape(str(info["engine"]), quote=True)
    new = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           'viewBox="%s" preserveAspectRatio="xMidYMid meet" '
           'style="height:%.1fmm;width:100%%;display:block;%s"%s>'
           % (view, height_mm, extra_style, attrs))
    return unique_svg_ids(txt[m.start():].replace(tag, new, 1))


def _norm_label(value):
    s = str(value).strip()
    if len(s) >= 2 and s.startswith("$") and s.endswith("$"):
        s = s[1:-1]
    return re.sub(r"_\{([^{}]+)\}", r"_\1", s)


def expected_vertices(name, params):
    """Вершины, явно названные в параметрах чертежа."""
    p = dict(params or {})
    if p.get("_svg_spec"):
        return expected_vertices(name, p["_svg_spec"])
    out = []
    ignored = set(p.get("hide_labels") or []) if isinstance(p.get("hide_labels"), list) else set()

    def add(value):
        if value is None or isinstance(value, (bool, int, float)):
            return
        if isinstance(value, (list, tuple)):
            for v in value:
                add(v)
            return
        if isinstance(value, str) and value.strip():
            if value in ignored:
                return
            v = _norm_label(value)
            # Числа и подписи величин не являются названиями вершин.
            if re.fullmatch(r"[A-Za-zА-Яа-яЁё](?:_(?:[A-Za-z0-9]+))?'*", v):
                out.append(v)

    labels = p.get("labels")
    if name != "sketch" or p.get("kind"):
        if isinstance(labels, dict):
            add(list(labels.values()))
        elif isinstance(labels, list):
            add(labels)

    for key in (
        "verts", "names1", "names2", "chord_labels", "diameter_labels", "midpoint_labels",
        "center_label", "radius_point", "vertex_label", "median_label", "altitude_label",
        "bisector_label", "a_name", "b_name", "name_m", "name_n", "name_o",
        "vertex", "median", "altitude", "bisector", "right_angle",
    ):
        add(p.get(key))

    if name in ("angle", "triangle", "right-triangle") or p.get("kind") == "angle":
        for key in ("ray1", "ray2_label", "ray3"):
            add(p.get(key))
    if isinstance(p.get("center"), str):
        add(p["center"])
    if name in ("right-triangle",) or isinstance(p.get("kind"), str):
        if name == "right-triangle" and p.get("sides", True):
            add(p.get("names"))
    if name in ("parallel-secant", "sim-tri-sides", "parallel"):
        add(p.get("names"))

    points = p.get("points")
    if isinstance(points, dict):
        if name != "sketch" or p.get("labels") is not False:
            add(list(points))
    elif isinstance(points, list):
        for pt in points:
            if isinstance(pt, (list, tuple)) and len(pt) > 2:
                add(pt[2])

    if isinstance(p.get("angles"), dict):
        add(list(p["angles"]))

    rename = dict(p.get("rename") or {})
    rename = {_norm_label(k): _norm_label(v) for k, v in rename.items() if v not in (None, "")}
    out = [rename.get(v, v) for v in out]
    add(list((p.get("rename") or {}).values()))

    if p.get("fallback"):
        fb = p["fallback"]
        out += expected_vertices(fb.get("kind", ""), fb)

    # Прежние буквы, которые заменены через rename, больше не должны требоваться.
    return list(dict.fromkeys(out))


DRAWING_INDEX = 0


def next_drawing_index():
    global DRAWING_INDEX
    DRAWING_INDEX += 1
    return DRAWING_INDEX


def check_figure_labels(cs, document):
    """Проверить подписи и ссылки на глифы в каждом встроенном чертеже листа."""
    import xml.etree.ElementTree as ET

    found = {}
    for m in re.finditer(r'<div class="fig"(?:\s+data-figure="(\d+)")?>(.*?)</div>', document, flags=re.S):
        if m.group(1) is not None:
            found[int(m.group(1))] = m.group(2)

    errors = []
    seen_ids = set()
    index = 0
    for sec in cs.get("sections", []):
        if sec.get("kind") != "drawings":
            continue
        for it in sec.get("items", []) or []:
            index += 1
            if is_image(it):
                continue
            name, params = figure_of(it)
            expected = expected_vertices(name, params)
            prefix = "Чертёж %d (%s): " % (index, name)
            markup = found.get(index, "")
            if not markup:
                if expected:
                    errors.append(prefix + "чертёж не построен; на нём нет вершин " + ", ".join(expected))
                continue
            start = markup.find("<svg")
            if start < 0:
                if expected:
                    errors.append(prefix + "не удалось проверить подписи вершин: нет SVG")
                continue
            try:
                root = ET.fromstring(markup[start:])
            except ET.ParseError as e:
                errors.append(prefix + "не удалось прочитать SVG: %s" % e)
                continue

            local_ids = set()
            for el in root.iter():
                ident = el.get("id")
                if ident:
                    if ident in seen_ids or ident in local_ids:
                        errors.append(prefix + "повторяющийся идентификатор SVG %s" % ident)
                    local_ids.add(ident)
            seen_ids.update(local_ids)
            for el in root.iter():
                for attr, val in el.attrib.items():
                    refs = []
                    if attr in ("href", "{http://www.w3.org/1999/xlink}href") and val.startswith("#"):
                        refs.append(val[1:])
                    refs += re.findall(r"url\(#([^)]+)\)", val)
                    for ref in refs:
                        if ref not in local_ids:
                            errors.append(prefix + "ссылка SVG на элемент другого чертежа: %s" % ref)

            if root.get("data-engine") == "svg":
                actual = []
                for el in root.iter():
                    if el.tag.rsplit("}", 1)[-1] == "text":
                        value = el.get("data-label")
                        actual.append("".join(el.itertext()) if value is None else value)
            else:
                actual = json.loads(root.get("data-labels", "[]"))
                for el in root.iter():
                    if el.tag.rsplit("}", 1)[-1] == "text":
                        actual.append("".join(el.itertext()))
            actual_set = {_norm_label(v) for v in actual}
            missing = [v for v in expected if v not in actual_set]
            if missing:
                errors.append(prefix + "на чертеже нет вершин, указанных в параметрах: " + ", ".join(missing)
                              + ". Подписи чертежа: " + (", ".join(dict.fromkeys(actual)) or "нет"))
    if errors:
        raise ValueError("\n".join(dict.fromkeys(errors)))
