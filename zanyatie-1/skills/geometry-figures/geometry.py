#!/usr/bin/env python3
"""Геометрические чертежи и графики функций в SVG."""
import argparse
import math
import sys
from html import escape
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import calculate, run


def fmt(v):
    return f"{v:g}".replace(".", ",")


def text(x, y, s, anchor="middle", size=20):
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}">{escape(str(s))}</text>'


def ln(a, b, dash=False, width=2):
    d = ' stroke-dasharray="7 5"' if dash else ""
    return f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#111" stroke-width="{width}"{d}/>'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="kind", required=True)

    def add(name, help):
        q = sub.add_parser(name, help=help)
        q.add_argument("--out", required=True)
        q.add_argument("--grid", action="store_true", help="показать сетку")
        return q

    t = add("triangle", "треугольник по трём сторонам")
    t.add_argument("--sides", nargs=3, type=float, required=True, metavar=("AB", "BC", "CA"))
    t.add_argument("--hide-sides", action="store_true", help="не подписывать длины")
    t.add_argument("--median", choices=["A", "B", "C"], help="провести медиану из вершины")

    r = add("rectangle", "прямоугольник")
    r.add_argument("--width", type=float, required=True)
    r.add_argument("--height", type=float, required=True)
    r.add_argument("--diagonal", action="store_true")

    c = add("circle", "окружность")
    c.add_argument("--radius", type=float, required=True)
    c.add_argument("--diameter", action="store_true")

    f = add("plot", "график линейной или квадратичной функции y = ax² + bx + c")
    f.add_argument("--a", type=float, default=0)
    f.add_argument("--b", type=float, default=1)
    f.add_argument("--c", type=float, default=0)
    f.add_argument("--range", type=int, default=5, dest="rng", help="границы осей от -N до N")

    a = p.parse_args()
    for k, v in vars(a).items():
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if isinstance(x, float) and not math.isfinite(x):
                raise ValueError(f"Некорректное число: {k}")

    body = []
    W, H = 600, 440
    if a.kind == "triangle":
        c_, a_, b_ = a.sides  # AB, BC, CA
        if min(a_, b_, c_) <= 0 or not (a_ + b_ > c_ and a_ + c_ > b_ and b_ + c_ > a_):
            raise ValueError("Треугольник с такими сторонами не существует")
        # A слева внизу, B справа внизу, C сверху.
        x = (b_ * b_ + c_ * c_ - a_ * a_) / (2 * c_)
        y = math.sqrt(max(0, b_ * b_ - x * x))
        if y < 1e-10:
            raise ValueError("Треугольник вырожден")
        raw = {"A": (0.0, 0.0), "B": (c_, 0.0), "C": (x, -y)}
        xs = [v[0] for v in raw.values()]
        scale = min(460 / (max(xs) - min(xs)), 320 / y)
        ox = (W - (max(xs) - min(xs)) * scale) / 2 - min(xs) * scale
        oy = 220 + y * scale / 2
        pts = {k: (ox + v[0] * scale, oy + v[1] * scale) for k, v in raw.items()}
        if a.grid:
            body += grid(W, H)
        for u, v, length in (("A", "B", c_), ("B", "C", a_), ("C", "A", b_)):
            body.append(ln(pts[u], pts[v]))
        gx = sum(v[0] for v in pts.values()) / 3
        gy = sum(v[1] for v in pts.values()) / 3

        def outward(pt, dist):
            dx, dy = pt[0] - gx, pt[1] - gy
            n = math.hypot(dx, dy) or 1
            return pt[0] + dx / n * dist, pt[1] + dy / n * dist

        for k, pt in pts.items():
            q = outward(pt, 24)
            body.append(f'<circle cx="{pt[0]:.1f}" cy="{pt[1]:.1f}" r="3"/>')
            body.append(text(q[0], q[1] + 6, k, size=23))
        if not a.hide_sides:
            for u, v, length in (("A", "B", c_), ("B", "C", a_), ("C", "A", b_)):
                m = ((pts[u][0] + pts[v][0]) / 2, (pts[u][1] + pts[v][1]) / 2)
                q = outward(m, 25)
                body.append(text(q[0], q[1] + 6, fmt(length)))
        if a.median:
            u, v = [k for k in "ABC" if k != a.median]
            m = ((pts[u][0] + pts[v][0]) / 2, (pts[u][1] + pts[v][1]) / 2)
            body.append(ln(pts[a.median], m, dash=True))
            q = outward(m, 15)
            # Подпись M ставим поперёк стороны, рядом с серединой.
            body.append(text(m[0] + (gx-m[0]) * .12 + 14, m[1] + (gy-m[1]) * .12 - 5, "M"))

    elif a.kind == "rectangle":
        if a.width <= 0 or a.height <= 0:
            raise ValueError("Стороны должны быть положительными")
        scale = min(440 / a.width, 300 / a.height)
        w, h = a.width * scale, a.height * scale
        x, y = (W-w)/2, (H-h)/2
        if a.grid:
            body += grid(W, H)
        pts = [(x,y+h),(x+w,y+h),(x+w,y),(x,y)]
        body.append('<polygon points="' + " ".join(f"{u:.1f},{v:.1f}" for u,v in pts) + '" fill="none" stroke="#111" stroke-width="2"/>')
        for (u,v), name, dx, dy in zip(pts, "ABCD", [-18,18,18,-18], [20,20,-10,-10]):
            body.append(text(u+dx,v+dy,name,size=23))
        mark = min(14, w/4, h/4)
        body.append(f'<path d="M{x},{y+h-mark}h{mark}v{mark}" fill="none" stroke="#111"/>')
        body += [text(W/2,y+h+28,fmt(a.width)), text(x+w+14,H/2+6,fmt(a.height),anchor="start")]
        if a.diagonal:
            body.append(ln(pts[0],pts[2],dash=True))

    elif a.kind == "circle":
        if a.radius <= 0:
            raise ValueError("Радиус должен быть положительным")
        if a.grid:
            body += grid(W,H)
        cx,cy,r = 300,220,165
        body.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#111" stroke-width="2"/>')
        if a.diameter:
            body += [ln((cx-r,cy),(cx+r,cy)),text(cx-r-16,cy+6,"A"),text(cx+r+16,cy+6,"B"),
                     text(cx+r/2,cy-12,fmt(a.radius*2))]
            body.append(text(cx,cy-12,"O"))
        else:
            body += [ln((cx,cy),(cx+r,cy)),text(cx+r+16,cy+6,"A"),text(cx+r/2,cy-12,fmt(a.radius))]
            body.append(text(cx-12,cy+22,"O"))
        body.append(f'<circle cx="{cx}" cy="{cy}" r="3"/>')

    elif a.kind == "plot":
        n = a.rng
        if not 2 <= n <= 20:
            raise ValueError("--range: от 2 до 20")
        W = H = 520
        m = 35
        unit = (W-2*m)/(2*n)
        X = lambda x: m+(x+n)*unit
        Y = lambda y: H-m-(y+n)*unit
        if a.grid:
            for i in range(-n,n+1):
                body += [ln((X(i),Y(-n)),(X(i),Y(n)),width=.5).replace("#111","#ccc"),
                         ln((X(-n),Y(i)),(X(n),Y(i)),width=.5).replace("#111","#ccc")]
        body += [ln((X(-n),Y(0)),(X(n),Y(0)),width=1.3),ln((X(0),Y(-n)),(X(0),Y(n)),width=1.3),
                 text(X(n)+15,Y(0)+5,"x"),text(X(0)+12,Y(n)-10,"y")]
        step = 1 if n <= 10 else 2
        for i in range(-n,n+1):
            if i and i % step == 0:
                body += [text(X(i),Y(0)+18,i,size=12),text(X(0)-8,Y(i)+4,i,anchor="end",size=12)]
        points = []
        for j in range(801):
            x = -n + 2*n*j/800
            y = a.a*x*x+a.b*x+a.c
            points.append(f"{X(x):.2f},{Y(y):.2f}")
        body.append(f'<defs><clipPath id="p"><rect x="{m}" y="{m}" width="{W-2*m}" height="{H-2*m}"/></clipPath></defs>')
        body.append('<polyline clip-path="url(#p)" points="' + " ".join(points) + '" fill="none" stroke="#111" stroke-width="2.5"/>')

    out = Path(a.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
           '<rect width="100%" height="100%" fill="white"/>'
           '<g fill="#111" font-family="Liberation Serif, Times New Roman, DejaVu Serif, serif">'
           + "".join(body) + "</g></svg>\n")
    out.write_text(svg,encoding="utf-8")
    print(out.resolve())


def grid(w,h):
    return ([ln((x,0),(x,h),width=.5).replace("#111","#ddd") for x in range(0,w+1,20)]
            + [ln((0,y),(w,y),width=.5).replace("#111","#ddd") for y in range(0,h+1,20)])


if __name__ == "__main__":
    run(main)
