#!/usr/bin/env python3
"""Схемы SVG для урока: цепочка, цикл, сравнение, столбчатая диаграмма, растение, Graphviz."""
import argparse
import math
import re
import shutil
import subprocess
import sys
import textwrap
from html import escape
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import read_json, run


METADATA = """<metadata xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:dc="http://purl.org/dc/elements/1.1/"><rdf:RDF><rdf:Description rdf:about=""><dc:creator>учебный набор курса</dc:creator><dc:description>Схема создана для учебного курса «ИИ-агенты для учителя».</dc:description><dc:rights>MIT</dc:rights></rdf:Description></rdf:RDF></metadata>"""


def label(x, y, value, width=20, size=18, anchor="middle"):
    lines = []
    for part in str(value).split("\n"):
        lines += textwrap.wrap(part, width=width) or [""]
    start = y - (len(lines) - 1) * (size + 3) / 2
    spans = "".join(
        f'<tspan x="{x:.1f}" y="{start+i*(size+3):.1f}">{escape(t)}</tspan>'
        for i, t in enumerate(lines)
    )
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" dominant-baseline="middle">{spans}</text>'


def arrowhead(x1, y1, x2, y2):
    angle = math.atan2(y2-y1, x2-x1)
    size = 13
    pts = [(x2,y2)]
    for delta in (-0.45, 0.45):
        pts.append((x2-size*math.cos(angle+delta), y2-size*math.sin(angle+delta)))
    return '<polygon points="' + " ".join(f"{x:.1f},{y:.1f}" for x,y in pts) + '" fill="#222"/>'


def save(path, title, w, h, body):
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<title>{escape(title)}</title>
{METADATA}
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#222"/></marker></defs>
<rect width="100%" height="100%" fill="white"/>
<g font-family="DejaVu Sans, Liberation Sans, Arial, sans-serif" fill="#111">
{label(w/2, 32, title, width=60, size=24)}
{body}
</g></svg>
"""
    out.write_text(svg, encoding="utf-8")
    print(out.resolve())


def fallback_graph(d, out, key, ids):
    """Запасная схема без Graphviz: уровни сверху вниз."""
    nodes, edges = d["nodes"], d.get("edges", [])
    if len(nodes) > 16:
        raise ValueError("Без Graphviz допускается не более 16 узлов")
    hide = set() if key else set(d.get("hide", []))
    incoming = {i: 0 for i in ids}
    for e in edges:
        incoming[str(e[1])] += 1
    level = {i: 0 for i in ids}
    # Ограниченное число проходов позволяет рисовать и графы с циклами.
    for _ in range(len(ids)):
        changed = False
        for e in edges:
            a, b = str(e[0]), str(e[1])
            if level[b] < level[a] + 1 and level[a] + 1 < 6:
                level[b] = level[a] + 1
                changed = True
        if not changed:
            break
    groups = {}
    for i in ids:
        groups.setdefault(level[i], []).append(i)
    cols = max(len(v) for v in groups.values())
    w = max(700, cols * 220)
    h = 100 + (max(groups) + 1) * 150
    pos = {}
    for lv, group in groups.items():
        for j, i in enumerate(group):
            pos[i] = (w * (j + 1) / (len(group) + 1), 110 + lv * 150)
    bw, bh = 190, 70
    body = []
    for e in edges:
        c1, c2 = pos[str(e[0])], pos[str(e[1])]
        dx, dy = c2[0] - c1[0], c2[1] - c1[1]
        if dx == dy == 0:
            continue
        tx = (bw / 2 + 4) / abs(dx) if dx else float("inf")
        ty = (bh / 2 + 4) / abs(dy) if dy else float("inf")
        t = min(tx, ty)
        x1, y1 = c1[0] + dx*t, c1[1] + dy*t
        x2, y2 = c2[0] - dx*t, c2[1] - dy*t
        body.append(f'<path d="M{x1:.1f},{y1:.1f}L{x2:.1f},{y2:.1f}" stroke="#222" stroke-width="2"/>')
        if d.get("directed", True):
            body.append(arrowhead(x1,y1,x2,y2))
        if len(e) == 3:
            body.append(label((x1+x2)/2 + 12, (y1+y2)/2, e[2], width=18, size=14))
    for j, n in enumerate(nodes):
        x, y = pos[ids[j]]
        t = str(j+1) if j+1 in hide else str(n.get("label", n["id"]))
        body.append(f'<rect x="{x-bw/2:.1f}" y="{y-bh/2:.1f}" width="{bw}" height="{bh}" rx="10" fill="#fff" stroke="#222" stroke-width="2"/>')
        body.append(label(x, y, t, width=17, size=16))
    return save(out, d.get("title", "Схема"), w, h, "".join(body))


def draw_plant(d, out, key=False):
    """Органы цветкового растения: короткие выноски к каждому органу."""
    title = d.get("title", "Органы цветкового растения")
    # Номер, название, сторона, начало выноски, конец выноски на органе, y.
    parts = [
        (1, "Лист", "left", 232, 274, 190),
        (2, "Стебель", "right", 384, 350, 250),
        (3, "Корень", "left", 292, 325, 340),
        (4, "Цветок", "right", 432, 390, 78),
    ]
    labels = []
    for n, name, side, start, end, y in parts:
        text = f"{n} — {name}" if key else str(n)
        anchor = "end" if side == "left" else "start"
        tx = start - 8 if side == "left" else start + 8
        labels.append(f'<path d="M{start} {y} H{end}" stroke="#555" stroke-width="1.5" fill="none"/>')
        labels.append(f'<text x="{tx}" y="{y + 7}" text-anchor="{anchor}">{text}</text>')

    # Одинаковый центр рисунка; в ключе оставлено место для названий органов.
    x, w = (100, 500) if key else (185, 295)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="375" viewBox="{x} 20 {w} 375">
<title>{escape(title)}</title>
{METADATA}
<rect x="{x}" y="20" width="{w}" height="375" fill="white"/>
<path d="M250 285 H450" stroke="#777" stroke-dasharray="6 5"/>
<path d="M350 90 V290" stroke="#222" stroke-width="7" fill="none"/>
<path d="M350 290 Q335 330 300 375 M350 290 Q360 340 365 382 M350 292 Q390 330 425 360 M330 330 L350 350" stroke="#222" stroke-width="4" fill="none"/>
<path d="M350 220 Q260 220 250 160 Q320 155 350 220Z M350 180 Q435 175 450 120 Q380 115 350 180Z" fill="#eee" stroke="#222" stroke-width="3"/>
<g fill="#fff" stroke="#222" stroke-width="2"><circle cx="350" cy="55" r="22"/><circle cx="378" cy="78" r="22"/><circle cx="365" cy="108" r="22"/><circle cx="333" cy="108" r="22"/><circle cx="322" cy="78" r="22"/><circle cx="350" cy="82" r="15" fill="#ccc"/></g>
<g font-family="DejaVu Sans, Arial, sans-serif" font-size="22" fill="#111">
{chr(10).join(labels)}
</g></svg>
"""
    p = Path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(svg, encoding="utf-8")
    print(p.resolve())


def draw(d, out, key=False):
    kind = d.get("type")
    if kind == "plant":
        return draw_plant(d, out, key)
    title = d.get("title", "Схема")
    hide = set() if key else set(d.get("hide", []))

    if kind in ("flow", "cycle"):
        items = d.get("items", [])
        if not isinstance(items, list) or not 2 <= len(items) <= 8:
            raise ValueError("items: нужно от 2 до 8 элементов")
        if any(not isinstance(i, int) or i < 1 or i > len(items) for i in d.get("hide", [])):
            raise ValueError("hide: номера скрываемых элементов начинаются с 1")
        texts = [str(i + 1) if i + 1 in hide else str(v) for i, v in enumerate(items)]
        body = []
        if kind == "flow":
            # Вертикальная цепочка хорошо читается на листе A4.
            w, h = 700, 80 + len(items) * 115
            for i, t in enumerate(texts):
                y = 70 + i * 115
                body.append(f'<rect x="100" y="{y}" width="500" height="75" rx="10" fill="#fff" stroke="#222" stroke-width="2"/>')
                body.append(label(350, y + 37, t, width=43))
                if i < len(items) - 1:
                    body.append(f'<path d="M350,{y+75}V{y+112}" stroke="#222" stroke-width="2"/>')
                    body.append(arrowhead(350,y+75,350,y+112))
        else:
            w = h = 800
            cx, cy = 415, 425
            rx, ry = 285, 285
            bw, bh = 190, 90
            centers = []
            for i in range(len(items)):
                ang = -math.pi / 2 + 2 * math.pi * i / len(items)
                centers.append((cx + rx * math.cos(ang), cy + ry * math.sin(ang)))

            def edge(c1, c2):
                dx, dy = c2[0] - c1[0], c2[1] - c1[1]
                tx = (bw / 2 + 6) / abs(dx) if dx else float("inf")
                ty = (bh / 2 + 6) / abs(dy) if dy else float("inf")
                t = min(tx, ty)
                return c1[0] + dx * t, c1[1] + dy * t

            for i in range(len(items)):
                c1, c2 = centers[i], centers[(i + 1) % len(items)]
                x1, y1 = edge(c1, c2)
                x2, y2 = edge(c2, c1)
                body.append(f'<path d="M{x1:.1f},{y1:.1f}L{x2:.1f},{y2:.1f}" stroke="#222" stroke-width="2"/>')
                body.append(arrowhead(x1,y1,x2,y2))
            for (x, y), t in zip(centers, texts):
                body.append(f'<rect x="{x-bw/2:.1f}" y="{y-bh/2:.1f}" width="{bw}" height="{bh}" rx="10" fill="#fff" stroke="#222" stroke-width="2"/>')
                body.append(label(x, y, t, width=16, size=16))
        return save(out, title, w, h, "".join(body))

    if kind == "bar":
        items = d.get("items", [])
        if not isinstance(items, list) or not 1 <= len(items) <= 12:
            raise ValueError("items: нужно от 1 до 12 пар [название, число]")
        for it in items:
            if not isinstance(it, list) or len(it) != 2 or isinstance(it[1], bool) or not isinstance(it[1], (int, float)) or not math.isfinite(it[1]) or it[1] < 0:
                raise ValueError("Каждый элемент: [название, неотрицательное число]")
        w, h = 900, 120 + len(items) * 65
        mx = max(v for _, v in items) or 1
        body = []
        for i, (name, value) in enumerate(items):
            y = 75 + i * 65
            length = 480 * value / mx
            body.append(label(20, y + 20, name, width=22, size=16, anchor="start"))
            body.append(f'<rect x="290" y="{y}" width="{length:.1f}" height="40" fill="#ddd" stroke="#222"/>')
            shown = "?" if i + 1 in hide else f"{value:g}"
            body.append(label(300 + length, y + 20, shown, size=17, anchor="start"))
        body.append(label(450, h - 20, d.get("unit", ""), size=16))
        return save(out, title, w, h, "".join(body))

    if kind == "graph":
        nodes, edges = d.get("nodes", []), d.get("edges", [])
        if not nodes:
            raise ValueError("Нужны nodes и edges")
        ids = [str(n["id"]) for n in nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("Повторяются id узлов")
        # Проверяем связи до отрисовки.
        for e in edges:
            if not isinstance(e, list) or len(e) not in (2, 3):
                raise ValueError("Ребро: [откуда, куда] или [откуда, куда, подпись]")
            if str(e[0]) not in ids or str(e[1]) not in ids:
                raise ValueError(f"Неизвестный узел в ребре: {e}")
        exe = shutil.which("dot")
        if not exe:
            return fallback_graph(d, out, key, ids)
        q = lambda s: '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
        lines = ['digraph G {', 'graph [rankdir=TB, bgcolor="white", fontname="DejaVu Sans", labelloc=t, label=' + q(title) + '];',
                 'node [shape=box, style="rounded", fontname="DejaVu Sans"];', 'edge [fontname="DejaVu Sans"];']
        index = {v: f"n{i}" for i, v in enumerate(ids)}
        for i, n in enumerate(nodes):
            text = str(i + 1) if i + 1 in hide else str(n.get("label", n["id"]))
            lines.append(f"{index[ids[i]]} [label={q(text)}];")
        for e in edges:
            if not isinstance(e, list) or len(e) not in (2, 3):
                raise ValueError("Ребро: [откуда, куда] или [откуда, куда, подпись]")
            a, b = str(e[0]), str(e[1])
            if a not in index or b not in index:
                raise ValueError(f"Неизвестный узел в ребре: {e}")
            attrs = f" [label={q(e[2])}]" if len(e) == 3 else ""
            if not d.get("directed", True):
                attrs = " [dir=none" + (f", label={q(e[2])}" if len(e) == 3 else "") + "]"
            lines.append(f"{index[a]} -> {index[b]}{attrs};")
        lines.append("}")
        r = subprocess.run([exe, "-Tsvg"], input="\n".join(lines), text=True, encoding="utf-8", capture_output=True)
        if r.returncode:
            raise ValueError("Ошибка Graphviz: " + r.stderr)
        p = Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        svg = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + "\n" + METADATA, r.stdout, count=1)
        p.write_text(svg, encoding="utf-8")
        print(p.resolve())
        return

    raise ValueError("type: допустимо flow, cycle, bar, graph или plant")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", help="описание схемы JSON")
    p.add_argument("--out", required=True, help="выходной SVG")
    p.add_argument("--key", action="store_true", help="показать скрытые подписи для ключа")
    a = p.parse_args()
    draw(read_json(a.spec), a.out, a.key)


if __name__ == "__main__":
    run(main)
