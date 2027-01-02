# -*- coding: utf-8 -*-
"""Мост между движками листов и навыком geometry-figures.

Чертёж описывается в спеке именем фигуры и параметрами:

    {"text": "Проведи медиану из вершины B.", "figure": "triangle-median",
     "params": {"vertex": "B"}, "draw_h_mm": 32}

Здесь он собирается через TikZ, кэшируется и отдаётся движку как PNG
(ReportLab) или как inline-SVG (HTML).
"""

from __future__ import annotations

import hashlib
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


def fallback_svg(name, params, svg_path):
    """Простой чертёж чистым SVG (geometry.py): без LaTeX и без интернета."""
    skill = Path(__file__).resolve().parent.parent / "geometry-figures"
    if str(skill) not in sys.path:
        sys.path.insert(0, str(skill))
    import geometry
    if isinstance(params, dict) and params.get("fallback"):
        spec = dict(params["fallback"])
    elif name in TIKZ_TO_SVG:
        spec = dict(TIKZ_TO_SVG[name])
        v = (params or {}).get("vertex")
        if v:
            for k in ("median", "altitude", "bisector"):
                if k in spec:
                    spec[k] = v
    elif isinstance(name, str) and name in getattr(geometry, "FIG_KINDS", {}):
        spec = dict(params or {})
        spec["kind"] = name
    else:
        raise RuntimeError("для фигуры «%s» нужен Tectonic, запасного SVG нет; "
                           "агент может скачать Tectonic: render_figure.py fetch-tectonic" % name)
    geometry.draw_spec(spec, svg_path)
    txt = Path(svg_path).read_text(encoding="utf-8")
    m = re.search(r'width="([\d.]+)mm"\s+height="([\d.]+)mm"', txt)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (60.0, 45.0)
    return {"name": name, "w_mm": w, "h_mm": h, "png": None, "svg": str(svg_path), "engine": "svg"}


def asset(item, cell_mm=5.0):
    """Собрать (или взять из кэша) чертёж. Возвращает dict с png/svg и размерами."""
    if is_image(item):
        return image_asset(item)
    name, params = figure_of(item)
    if not name:
        raise ValueError("У элемента блока drawings нет поля \"figure\": %r" % (item,))
    key = hashlib.sha1(
        json.dumps([name, params, cell_mm, bool(renderer().find_tectonic())], sort_keys=True, ensure_ascii=False)
        .encode("utf-8")).hexdigest()[:16]
    out = CACHE / ("%s-%s" % (name, key))
    png, svg = Path(str(out) + ".png"), Path(str(out) + ".svg")
    meta = Path(str(out) + ".json")
    if meta.exists() and png.exists():
        info = json.loads(meta.read_text(encoding="utf-8"))
        info["png"] = str(png)
        info["svg"] = str(svg) if svg.exists() else None
        return info
    CACHE.mkdir(parents=True, exist_ok=True)
    mod = renderer()
    info = None
    if mod.find_tectonic():
        try:
            res = mod.render(name, params, str(out), dpi=600, unit_mm=cell_mm)
            info = {"name": name, "w_mm": res["w_mm"], "h_mm": res["h_mm"],
                    "png": str(png), "svg": str(svg) if svg.exists() else None,
                    "engine": "tikz"}
        except Exception as e:  # noqa: BLE001
            sys.stderr.write("  TikZ-чертёж %s не собрался (%s); запасной SVG.\n" % (name, e))
    else:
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


def inline_svg(info, height_mm, extra_style=""):
    """SVG-разметка чертежа для вставки прямо в HTML-лист."""
    if not info.get("svg"):
        return ""
    txt = Path(info["svg"]).read_text(encoding="utf-8")
    txt = re.sub(r"<\?xml.*?\?>", "", txt, flags=re.S)
    txt = re.sub(r"<!--.*?-->", "", txt, flags=re.S)
    m = _SVG_ROOT.search(txt)
    if not m:
        return ""
    tag = m.group(0)
    vb = re.search(r"viewBox\s*=\s*[\"']([^\"']+)[\"']", tag)
    view = vb.group(1) if vb else "0 0 100 100"
    new = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s" '
           'preserveAspectRatio="xMidYMid meet" '
           'style="height:%.1fmm;width:100%%;display:block;%s">'
           % (view, height_mm, extra_style))
    return txt[:m.start()] + new + txt[m.end():]
