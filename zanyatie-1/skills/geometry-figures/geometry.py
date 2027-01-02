#!/usr/bin/env python3
"""Геометрические чертежи и графики функций в SVG."""
import argparse
import html
import math
import re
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


def text(x, y, s, anchor="middle", size=22):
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
            body.append(text(q[0], q[1] + 6, k, size=25))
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
            body.append(text(u+dx,v+dy,name,size=25))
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
                body += [text(X(i),Y(0)+18,i,size=14),text(X(0)-8,Y(i)+4,i,anchor="end",size=14)]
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




# ---------------------------------------------------------------- чертежи по описанию (JSON)
# Координаты в клетках (1 клетка = 5 мм), ось Y вверх, как в тетради.
# Пример: {"kind": "triangle", "sides": [5, 6, 7], "ticks": {"AB": 1}, "right_angle": "C",
#          "median": "A", "altitude": "B", "bisector": "C", "midline": "AB",
#          "angles": {"A": "40°"}, "side_labels": {"BC": "a"}, "hide_sides": true}

CELL = 20.0  # px на клетку
STROKE = 1.6


def _n(v):
    l = math.hypot(v[0], v[1])
    return (v[0] / l, v[1] / l) if l > 1e-12 else (0.0, 0.0)


def _sub(p, q):
    return (p[0] - q[0], p[1] - q[1])


def _add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def _mul(p, k):
    return (p[0] * k, p[1] * k)


def _mid(p, q):
    return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)


class Fig:
    def __init__(self):
        self.body = []
        self.pts = []  # все точки для рамки

    def track(self, *pts):
        self.pts += list(pts)

    def line(self, a, b, dash=False, width=STROKE):
        d = ' stroke-dasharray="6 4"' if dash else ""
        self.body.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#111" stroke-width="{width}"{d}/>')
        self.track(a, b)

    def poly(self, pts, close=True):
        for i in range(len(pts) - 1):
            self.line(pts[i], pts[i + 1])
        if close:
            self.line(pts[-1], pts[0])

    def dot(self, p):
        self.body.append(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="2.6" fill="#111"/>')
        self.track(p)

    def circle(self, c, r):
        self.body.append(f'<circle cx="{c[0]:.1f}" cy="{c[1]:.1f}" r="{r:.1f}" fill="none" stroke="#111" stroke-width="{STROKE}"/>')
        self.track((c[0] - r, c[1] - r), (c[0] + r, c[1] + r))

    def label(self, p, s, size=19):
        s = str(s)
        raw = s
        if len(s) >= 2 and s.startswith("$") and s.endswith("$"):
            s = s[1:-1]
        w = 0.58 * size * len(s)
        m = re.fullmatch(r"([A-Za-z])_(?:\{([A-Za-z0-9]+)\}|([A-Za-z0-9]+))", s)
        content = escape(s)
        extra = ""
        if m:
            content = (escape(m.group(1)) + '<tspan baseline-shift="sub" font-size="70%">'
                       + escape(m.group(2) or m.group(3)) + "</tspan>")
            extra = ' data-label="%s"' % escape(raw, quote=True)
        elif raw != s:
            extra = ' data-label="%s"' % escape(s, quote=True)
        style = "" if re.fullmatch(r"[A-Za-z](?:_(?:\{[A-Za-z0-9]+\}|[A-Za-z0-9]+))?'*", s) else ' font-style="normal"'
        self.body.append(f'<text x="{p[0]:.1f}" y="{p[1] + size * 0.35:.1f}" text-anchor="middle" font-size="{size}"{style}{extra}>{content}</text>')
        self.track((p[0] - w / 2, p[1] - size * 0.6), (p[0] + w / 2, p[1] + size * 0.6))

    def ticks(self, a, b, n=1):
        m = _mid(a, b)
        d = _n(_sub(b, a))
        q = (-d[1], d[0])
        offs = {1: [0], 2: [-3.5, 3.5], 3: [-6, 0, 6]}.get(int(n), [0])
        for o in offs:
            c = _add(m, _mul(d, o))
            self.line(_add(c, _mul(q, -6)), _add(c, _mul(q, 6)), width=1.4)

    def right_angle(self, b, p, q, s=11):
        u = _mul(_n(_sub(p, b)), s)
        w = _mul(_n(_sub(q, b)), s)
        a1, a2, a3 = _add(b, u), _add(_add(b, u), w), _add(b, w)
        self.body.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in (a1, a2, a3)) + '" fill="none" stroke="#111" stroke-width="1.2"/>')

    def angle_arc(self, b, p, q, r=20, n=1, label=None):
        a1 = math.atan2(p[1] - b[1], p[0] - b[0])
        a2 = math.atan2(q[1] - b[1], q[0] - b[0])
        diff = (a2 - a1) % (2 * math.pi)
        if diff > math.pi:
            a1, a2 = a2, a1
            diff = 2 * math.pi - diff
        for rr in ([r] if n == 1 else [r - 3.5, r + 3.5]):
            x1, y1 = b[0] + rr * math.cos(a1), b[1] + rr * math.sin(a1)
            x2, y2 = b[0] + rr * math.cos(a2), b[1] + rr * math.sin(a2)
            self.body.append(f'<path d="M{x1:.1f} {y1:.1f} A{rr:.1f} {rr:.1f} 0 0 1 {x2:.1f} {y2:.1f}" fill="none" stroke="#111" stroke-width="1.2"/>')
        if label:
            am = a1 + diff / 2
            self.label((b[0] + (r + 16) * math.cos(am), b[1] + (r + 16) * math.sin(am)), label, size=17)

    def svg(self, pad=10):
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        x0, y0 = min(xs) - pad, min(ys) - pad
        w, h = max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad
        # ширина и высота в мм: 1 клетка = 5 мм
        wmm, hmm = w / CELL * 5, h / CELL * 5
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{wmm:.1f}mm" height="{hmm:.1f}mm" '
                f'viewBox="{x0:.1f} {y0:.1f} {w:.1f} {h:.1f}">'
                ''
                '<g font-family="Tinos, Times New Roman, Liberation Serif, PT Serif, serif" font-style="italic" fill="#111">'
                + "".join(self.body) + "</g></svg>\n")


def _triangle_points(spec):
    if spec.get("vertices"):
        v = spec["vertices"]
        pts = {k: (float(v[k][0]) * CELL, -float(v[k][1]) * CELL) for k in "ABC"}
        return pts
    sides = spec.get("sides", [6, 7, 5])  # AB, BC, CA
    c_, a_, b_ = [float(x) for x in sides]
    if min(a_, b_, c_) <= 0 or not (a_ + b_ > c_ and a_ + c_ > b_ and b_ + c_ > a_):
        raise ValueError("Треугольник с такими сторонами не существует")
    x = (b_ * b_ + c_ * c_ - a_ * a_) / (2 * c_)
    y = math.sqrt(max(0.0, b_ * b_ - x * x))
    unit = CELL * float(spec.get("scale", 1))
    base = max(c_, 1)
    unit = min(unit, 9 * CELL / base) if not spec.get("scale") else unit
    return {"A": (0.0, 0.0), "B": (c_ * unit, 0.0), "C": (x * unit, -y * unit)}


def _vertex_labels(f, pts, names, center=None):
    if center is None:
        center = (sum(p[0] for p in pts.values()) / len(pts), sum(p[1] for p in pts.values()) / len(pts))
    for k, p in pts.items():
        d = _n(_sub(p, center))
        f.label(_add(p, _mul(d, 17)), names.get(k, k), size=20)
        f.dot(p)


def _side_ends(name):
    name = str(name).upper()
    if len(name) != 2:
        raise ValueError(f"Сторона задаётся двумя вершинами, например AB: {name}")
    return name[0], name[1]


def fig_triangle(spec):
    f = Fig()
    pts = _triangle_points(spec)
    names = spec.get("labels", {}) or {}
    f.poly([pts["A"], pts["B"], pts["C"]])
    center = tuple(sum(pts[k][i] for k in "ABC") / 3 for i in (0, 1))
    sides = {"AB": ("A", "B"), "BC": ("B", "C"), "CA": ("C", "A"), "AC": ("A", "C"), "CB": ("C", "B"), "BA": ("B", "A")}
    for side, n in (spec.get("ticks") or {}).items():
        u, v = sides[side.upper()]
        f.ticks(pts[u], pts[v], n)
    ra = spec.get("right_angle")
    if ra:
        ra = ra.upper()
        o = [k for k in "ABC" if k != ra]
        f.right_angle(pts[ra], pts[o[0]], pts[o[1]])
    for v, lab in (spec.get("angles") or {}).items():
        v = v.upper()
        o = [k for k in "ABC" if k != v]
        if spec.get("right_angle", "").upper() == v:
            continue
        f.angle_arc(pts[v], pts[o[0]], pts[o[1]], label=lab if lab not in (True, "") else None)
    for v in spec.get("equal_angles", []) or []:
        pass
    if spec.get("median"):
        v = spec["median"].upper()
        u, w = [k for k in "ABC" if k != v]
        m = _mid(pts[u], pts[w])
        f.line(pts[v], m, dash=bool(spec.get("dash", False)))
        f.dot(m)
        d = _n(_sub(m, center))
        f.label(_add(m, _mul(d, 15)), spec.get("median_label", "M"), size=18)
    if spec.get("altitude"):
        v = spec["altitude"].upper()
        u, w = [k for k in "ABC" if k != v]
        a, b = pts[u], pts[w]
        d = _sub(b, a)
        t = ((pts[v][0] - a[0]) * d[0] + (pts[v][1] - a[1]) * d[1]) / (d[0] ** 2 + d[1] ** 2)
        h = (a[0] + t * d[0], a[1] + t * d[1])
        if t < 0 or t > 1:  # основание вне стороны — продолжаем сторону
            ext = a if t < 0 else b
            f.line(ext, h, dash=True)
        f.line(pts[v], h)
        inside = _add(h, _mul(_n(_sub(pts[v], h)), 11))
        # прямой угол между высотой и стороной
        f.right_angle(h, pts[v], b if t < 1 else a, s=9)
        f.dot(h)
        dd = _n(_sub(h, center))
        f.label(_add(h, _mul(dd, 15)), spec.get("altitude_label", "H"), size=18)
    if spec.get("bisector"):
        v = spec["bisector"].upper()
        u, w = [k for k in "ABC" if k != v]
        lu = math.dist(pts[v], pts[u])
        lw = math.dist(pts[v], pts[w])
        # точка делит противоположную сторону пропорционально прилежащим сторонам
        t = lu / (lu + lw)
        p = (pts[u][0] + t * (pts[w][0] - pts[u][0]), pts[u][1] + t * (pts[w][1] - pts[u][1]))
        f.line(pts[v], p)
        f.dot(p)
        d = _n(_sub(p, center))
        f.label(_add(p, _mul(d, 15)), spec.get("bisector_label", "L"), size=18)
    if spec.get("midline"):
        u, w = _side_ends(spec["midline"])
        third = [k for k in "ABC" if k not in (u, w)][0]
        m1, m2 = _mid(pts[third], pts[u]), _mid(pts[third], pts[w])
        f.line(m1, m2)
        f.dot(m1)
        f.dot(m2)
        for j, nm in enumerate(spec.get("midpoint_labels", []) or []):
            if j < 2:
                point = (m1, m2)[j]
                d = _n(_sub(point, center))
                f.label(_add(point, _mul(d, 17)), nm, size=19)
    if not spec.get("hide_sides", True) and spec.get("sides"):
        ab, bc, ca = [float(x) for x in spec["sides"]]
        for side, val in (("AB", ab), ("BC", bc), ("CA", ca)):
            u, v = sides[side]
            m = _mid(pts[u], pts[v])
            f.label(_add(m, _mul(_n(_sub(m, center)), 17)), fmt(val), size=18)
    for side, lab in (spec.get("side_labels") or {}).items():
        u, v = sides[side.upper()]
        m = _mid(pts[u], pts[v])
        f.label(_add(m, _mul(_n(_sub(m, center)), 17)), lab, size=18)
    for name, p in (spec.get("points") or {}).items():
        pass
    _vertex_labels(f, pts, names, center)
    return f


def fig_circle(spec):
    f = Fig()
    r = 3.2 * CELL
    o = (0.0, 0.0)
    f.circle(o, r)
    if spec.get("center", True):
        f.dot(o)
        f.label((o[0] - 12, o[1] + 12), spec.get("center_label", "O"), size=19)
    on = lambda deg: (o[0] + r * math.cos(math.radians(deg)), o[1] - r * math.sin(math.radians(deg)))
    if spec.get("radius", True):
        ang = float(spec.get("radius_angle", 35))
        p = on(ang)
        f.line(o, p)
        f.dot(p)
        m = _mid(o, p)
        f.label((m[0] + 4, m[1] + 14), str(spec.get("radius_label", "R")), size=18)
        d = _n(_sub(p, o))
        f.label(_add(p, _mul(d, 16)), spec.get("radius_point", "A"), size=19)
    if spec.get("diameter"):
        a, b = on(150), on(-30)
        f.line(a, b)
        f.dot(a)
        f.dot(b)
        dl = spec.get("diameter_labels", ["M", "N"])
        f.label(_add(a, _mul(_n(_sub(a, o)), 16)), dl[0], size=19)
        f.label(_add(b, _mul(_n(_sub(b, o)), 16)), dl[1], size=19)
    if spec.get("chord"):
        a1, a2 = (float(x) for x in (spec["chord"] if isinstance(spec["chord"], list) else [200, 255]))
        a, b = on(a1), on(a2)
        f.line(a, b)
        f.dot(a)
        f.dot(b)
        cl = spec.get("chord_labels", ["C", "D"])
        f.label(_add(a, _mul(_n(_sub(a, o)), 21)), cl[0], size=19)
        f.label(_add(b, _mul(_n(_sub(b, o)), 21)), cl[1], size=19)
    if spec.get("tangent"):
        p = on(float(spec.get("tangent_angle", 90)))
        d = _n((-p[1], p[0]))
        a, b = _add(p, _mul(d, 2.2 * CELL)), _sub(p, _mul(d, 2.2 * CELL))
        f.line(a, b)
        f.line(o, p)
        f.right_angle(p, o, a, s=10)
        f.dot(p)
    return f


def fig_angle(spec):
    f = Fig()
    deg = float(spec.get("degrees", 50))
    L = 5.2 * CELL
    o = (0.0, 0.0)
    a = (L, 0.0)
    b = (L * math.cos(math.radians(deg)), -L * math.sin(math.radians(deg)))
    f.line(o, a)
    f.line(o, b)
    if spec.get("ray2_degrees") is not None:  # второй угол: биссектриса или луч внутри
        d2 = float(spec["ray2_degrees"])
        c = (L * 0.9 * math.cos(math.radians(d2)), -L * 0.9 * math.sin(math.radians(d2)))
        f.line(o, c)
        f.label((c[0] + 14 * math.cos(math.radians(d2)), c[1] - 14 * math.sin(math.radians(d2)) - 4), spec.get("ray2_label", "C"), size=19)
    if abs(deg - 90) < 1e-6:
        f.right_angle(o, a, b)
    else:
        f.angle_arc(o, a, b, r=26, label=spec.get("label"))
    f.dot(o)
    f.label((o[0] - 14, o[1] + 12), spec.get("vertex", "O"), size=19)
    f.label((a[0] + 14, a[1] + 6), spec.get("ray1", "A"), size=19)
    f.label((b[0] + 14 * math.cos(math.radians(deg)), b[1] - 14 * math.sin(math.radians(deg)) - 6), spec.get("ray3", "B"), size=19)
    return f


def fig_parallel(spec):
    """Две параллельные прямые и секущая; отмечаются углы из списка mark."""
    f = Fig()
    w = 8 * CELL
    h = 3.2 * CELL
    ang = math.radians(float(spec.get("degrees", 60)))
    dx = h / math.tan(ang)
    top_l, top_r = (-w / 2, -h / 2), (w / 2, -h / 2)
    bot_l, bot_r = (-w / 2, h / 2), (w / 2, h / 2)
    f.line(top_l, top_r)
    f.line(bot_l, bot_r)
    p_top = (dx / 2 + 0.2 * CELL, -h / 2)
    p_bot = (-dx / 2 + 0.2 * CELL, h / 2)
    ext = 1.3 * CELL
    d = _n(_sub(p_top, p_bot))
    f.line(_sub(p_bot, _mul(d, ext)), _add(p_top, _mul(d, ext)))
    for y, x in ((-h / 2, w / 2 - 1.2 * CELL), (h / 2, w / 2 - 1.2 * CELL)):
        f.body.append(f'<path d="M{x - 4:.1f} {y - 5:.1f} L{x + 3:.1f} {y:.1f} L{x - 4:.1f} {y + 5:.1f}" fill="none" stroke="#111" stroke-width="1.3"/>')
    names = spec.get("names", ["a", "b"])
    f.label((w / 2 + 10, -h / 2 + 4), names[0], size=18)
    f.label((w / 2 + 10, h / 2 + 4), names[1], size=18)
    f.label(_add(p_top, _mul(d, ext + 10)), "c", size=18)
    marks = spec.get("mark") or {}
    # углы: 1-4 у верхней прямой (1 правый верхний, далее против часовой), 5-8 у нижней
    names = {"1": (p_top, 0), "2": (p_top, 1), "3": (p_top, 2), "4": (p_top, 3),
             "5": (p_bot, 0), "6": (p_bot, 1), "7": (p_bot, 2), "8": (p_bot, 3)}
    dirs = [(1, 0), None]
    for k, lab in marks.items():
        p, idx = names[str(k)]
        up = _mul(d, 1)
        right = (1, 0)
        sectors = [(right, _mul(up, -1)), (_mul(up, -1), (-1, 0)), ((-1, 0), up), (up, right)]
        u, v = sectors[idx]
        f.angle_arc(p, _add(p, _mul(u, 30)), _add(p, _mul(v, 30)), r=17, label=str(lab) if lab else str(k))
    if not marks and spec.get("numbers", True):
        for k in names:
            p, idx = names[k]
            up = d
            sectors = [((1, 0), _mul(up, -1)), (_mul(up, -1), (-1, 0)), ((-1, 0), up), (up, (1, 0))]
            u, v = sectors[idx]
            bis = _n(_add(_n(u), _n(v)))
            f.label(_add(p, _mul(bis, 24)), k, size=16)
    return f


def fig_quad(spec):
    f = Fig()
    kind = spec["kind"]
    u = CELL
    if kind == "parallelogram":
        pts = [(0, 0), (6.4 * u, 0), (8 * u, -3.6 * u), (1.6 * u, -3.6 * u)]
    else:  # trapezoid
        pts = [(0, 0), (8 * u, 0), (6 * u, -3.6 * u), (2 * u, -3.6 * u)]
    names = spec.get("labels") or {}
    f.poly(pts)
    A, B, C, D = pts
    if spec.get("diagonals"):
        f.line(A, C, dash=bool(spec.get("dash", False)))
        f.line(B, D, dash=bool(spec.get("dash", False)))
        if kind == "parallelogram":
            o = _mid(A, C)
            f.dot(o)
            f.label((o[0] + 4, o[1] - 13), "O", size=18)
    if spec.get("midline") and kind == "trapezoid":
        m1, m2 = _mid(A, D), _mid(B, C)
        f.line(m1, m2)
    if spec.get("height"):
        top = D if kind == "parallelogram" else D
        f.line(top, (top[0], 0), dash=True)
        f.right_angle((top[0], 0), top, B, s=9)
    center = (sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4)
    for p, nm in zip(pts, "ABCD"):
        d = _n(_sub(p, center))
        f.label(_add(p, _mul(d, 17)), names.get(nm, nm), size=20)
    return f


FIG_KINDS = {
    "triangle": fig_triangle, "right-triangle": fig_triangle, "circle": fig_circle,
    "angle": fig_angle, "parallel": fig_parallel, "parallelogram": fig_quad, "trapezoid": fig_quad,
}


def draw_spec(spec, out):
    """Чертёж по описанию JSON -> SVG. Используется worksheet-maker (поле figure)."""
    kind = spec.get("kind")
    if kind not in FIG_KINDS:
        raise ValueError(f"Неизвестный чертёж «{kind}». Доступно: " + ", ".join(sorted(FIG_KINDS)))
    spec = dict(spec)
    labels = spec.get("labels")
    if isinstance(labels, (list, tuple)) and kind in ("triangle", "right-triangle", "parallelogram", "trapezoid"):
        spec["labels"] = dict(zip("ABCD", labels))
    if kind == "circle" and isinstance(spec.get("center"), str):
        spec.setdefault("center_label", spec["center"])
    if kind == "right-triangle" and not spec.get("right_angle"):
        spec.setdefault("vertices", {"A": [0, 0], "B": [6, 0], "C": [0, 4.5]})
        spec["right_angle"] = "A"
    fig = FIG_KINDS[kind](spec)
    rename = dict(spec.get("rename") or {})
    if kind == "circle" and isinstance(labels, dict):
        rename.update(labels)
    if rename:
        import xml.etree.ElementTree as ET
        for i, el in enumerate(fig.body):
            if not el.startswith("<text "):
                continue
            node = ET.fromstring(el)
            old = node.get("data-label")
            if old is None:
                old = "".join(node.itertext())
            if old not in rename:
                continue
            size = float(node.get("font-size"))
            x = float(node.get("x"))
            y = float(node.get("y")) - size * 0.35
            temp = Fig()
            temp.label((x, y), rename[old], size=size)
            fig.body[i] = temp.body[0]
    svg = fig.svg()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    return out


def svg_to_png(svg, png, dpi=200):
    """PNG из SVG: PyMuPDF, если есть, иначе Chrome/Edge."""
    svg, png = Path(svg), Path(png)
    try:
        import fitz
        doc = fitz.open(str(svg))
        doc[0].get_pixmap(dpi=dpi, alpha=False).save(str(png))
        return True
    except Exception:
        pass
    import os, shutil, subprocess, tempfile
    exe = None
    for name in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge", "msedge"):
        exe = shutil.which(name)
        if exe:
            break
    if not exe:
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            b = os.environ.get(env)
            if b:
                for c in (Path(b) / "Google/Chrome/Application/chrome.exe", Path(b) / "Microsoft/Edge/Application/msedge.exe"):
                    if c.is_file():
                        exe = str(c)
                        break
            if exe:
                break
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([exe, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}",
                        f"--screenshot={png.resolve()}", "--window-size=1200,900", svg.resolve().as_uri()],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return png.exists()


def cli_figure():
    """geometry.py figure --spec описание.json --out чертёж.svg [--png]"""
    import argparse
    import json
    p = argparse.ArgumentParser(description="Чертёж по описанию JSON (без LaTeX)")
    p.add_argument("cmd")
    p.add_argument("--spec", required=True, help="JSON-описание чертежа или сам JSON")
    p.add_argument("--out", required=True)
    p.add_argument("--png", action="store_true", help="дополнительно сохранить PNG")
    a = p.parse_args()
    src = a.spec.strip()
    spec = json.loads(src) if src.startswith("{") else json.loads(Path(src).read_text(encoding="utf-8"))
    out = draw_spec(spec, a.out)
    print(out.resolve())
    if a.png:
        png = out.with_suffix(".png")
        print(png.resolve() if svg_to_png(out, png) else "PNG не создан: нет PyMuPDF и Chrome/Edge")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "figure":
        run(cli_figure)
    else:
        run(main)
