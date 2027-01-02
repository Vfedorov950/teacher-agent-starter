#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Геометрические чертежи для рабочих листов: TikZ -> SVG + PNG.

Версия для курса: вместо xelatex (MiKTeX) используется Tectonic — один файл,
без прав администратора. Если Tectonic нет, агент сам скачивает его в папку
Тех/tectonic проекта (команда fetch-tectonic). При первой сборке Tectonic
скачивает нужные пакеты TeX из интернета и кладёт их в свой кэш.
SVG: dvisvgm, если есть; иначе pdftocairo; иначе PyMuPDF.

Один чертёж = одна функция из реестра FIGURES, которая возвращает тело
tikzpicture. Система координат: 1 единица = 1 клетка = 5 мм. Поэтому по
умолчанию фигура ложится на клетку листа без подгонки.

Команды:
    python render_figure.py list
    python render_figure.py triangle-median --params '{"labels":["A","B","C"]}' \
        --svg tri.svg --png tri.png
    python render_figure.py --sheet 7 -o sheet7.pdf     # контрольный лист

Печатает (при --json) ширину и высоту в мм при 5 мм на единицу.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CELL_MM = 5.0  # одна единица = 5 мм = одна клетка тетради

PREAMBLE = r"""\documentclass[border=1.6mm]{standalone}
\usepackage{fontspec}
\usepackage{polyglossia}
\setdefaultlanguage{russian}
\setmainfont{@@FONT@@}
\usepackage{tikz}
\usetikzlibrary{calc,arrows.meta}
\begin{document}
"""

TIKZSET = r"""\tikzset{
  fig/.style={draw=black, line width=0.9pt, line cap=round, line join=round},
  thinfig/.style={draw=black, line width=0.55pt, line cap=round, line join=round},
  dashfig/.style={draw=black, line width=0.55pt, dash pattern=on 2.4pt off 2pt},
  lbl/.style={font=\fontsize{12}{14}\selectfont, inner sep=1.1pt, draw=none},
  lblb/.style={font=\fontsize{12.5}{14.5}\selectfont, inner sep=1.0pt, draw=none},
  dot/.style={fill=black, draw=none, circle, inner sep=0.95pt},
  arr/.style={draw=black, line width=0.7pt, -{Stealth[length=2.4mm,width=1.7mm]}},
}"""


# ---------------------------------------------------------------- геометрия
def v_sub(p, q):
    return (p[0] - q[0], p[1] - q[1])


def v_add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def v_mul(p, k):
    return (p[0] * k, p[1] * k)


def v_norm(p):
    l = math.hypot(p[0], p[1])
    return (p[0] / l, p[1] / l) if l > 1e-12 else (0.0, 0.0)


def v_mid(p, q):
    return ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)


def v_perp(p):
    return (-p[1], p[0])


def angle_of(b, p):
    """Угол направления из b в p, в градусах."""
    return math.degrees(math.atan2(p[1] - b[1], p[0] - b[0]))


def fmt(p):
    return "(%.3f,%.3f)" % (p[0], p[1])


def cc(pts, name):
    return "".join(r"\coordinate (%s) at %s;" % (n, fmt(p)) for n, p in zip(name, pts))


def poly(pts, style="fig", close=False):
    coords = " -- ".join(fmt(p) for p in pts)
    if close:
        coords += " -- cycle"
    return r"\draw[%s] %s;" % (style, coords)


def line(p, q, style="fig"):
    return r"\draw[%s] %s -- %s;" % (style, fmt(p), fmt(q))


def dots(pts):
    return "".join(r"\fill %s circle (0.95pt);" % fmt(p) for p in pts)


def label(p, text, style="lbl", anchor=None, shift=(0.0, 0.0)):
    q = v_add(p, shift)
    opts = style + (", anchor=%s" % anchor if anchor else "")
    text = str(text)
    if not text.startswith("$") and (
        re.fullmatch(r"[A-Za-z](?:_(?:\{[A-Za-z0-9]+\}|[A-Za-z0-9]+))?'*", text)
        or "_" in text or "^" in text
    ):
        text = "$%s$" % text
    return r"\node[%s] at %s {%s};" % (opts, fmt(q), text)


def outward_label(center, point, text, style="lbl", gap=0.55):
    """Подпись снаружи от центра: текст отходит от точки в её сторону."""
    d = v_norm(v_sub(point, center))
    if d[0] > 0.35:
        anchor = "west"
    elif d[0] < -0.35:
        anchor = "east"
    elif d[1] > 0:
        anchor = "south"
    else:
        anchor = "north"
    return label(v_add(point, v_mul(d, gap)), text, style=style, anchor=anchor)


def vertex_labels(pts, names, k=1.0, anchor_of=None, shifts=None):
    """Буквы вершин — наружу от центра фигуры."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for i, (p, nm) in enumerate(zip(pts, names)):
        if shifts and i < len(shifts) and shifts[i]:
            off = shifts[i]
        else:
            d = v_norm(v_sub(p, (cx, cy)))
            off = v_mul(d, k)
        out.append(label(p, nm, shift=off))
    return "".join(out)


def ticks(p, q, n=1, size=0.55, gap=0.34, style="fig"):
    """Отметки равных отрезков: одна, две или три чёрточки поперёк."""
    m = v_mid(p, q)
    d = v_norm(v_sub(q, p))
    nrm = v_perp(d)
    offs = {1: [0.0], 2: [-gap, gap], 3: [-gap, 0.0, gap]}[n]
    out = []
    for o in offs:
        c = v_add(m, v_mul(d, o))
        a = v_add(c, v_mul(nrm, -size))
        b = v_add(c, v_mul(nrm, size))
        out.append(line(a, b, style))
    return "".join(out)


def arcs(p, q):
    """Дуга-отметка (для равных углов) — одна или две."""
    m = v_mid(p, q)
    d = v_norm(v_sub(q, p))
    nrm = v_perp(d)
    return "".join(line(v_add(m, v_mul(d, o)), v_add(m, v_mul(nrm, 0.0)), "thinfig") for o in [0.0])


def right_angle(b, p, q, s=1.15, style="thinfig"):
    u = v_mul(v_norm(v_sub(p, b)), s)
    w = v_mul(v_norm(v_sub(q, b)), s)
    return poly([v_add(b, u), v_add(v_add(b, u), w), v_add(b, w)], style)


def angle_mark(b, p, q, r=1.4, n=1, style="thinfig"):
    """Дуга (или две) внутри угла с вершиной b между лучами bp и bq."""
    a1, a2 = angle_of(b, p), angle_of(b, q)
    diff = (a2 - a1) % 360.0
    if diff > 180.0:
        a1, a2 = a2, a1
        diff = 360.0 - diff
    radii = [r] if n == 1 else [r - 0.22, r + 0.22]
    out = []
    for rr in radii:
        out.append(
            r"\draw[%s] %s ++(%.2f:%.3f) arc[start angle=%.2f, end angle=%.2f, radius=%.3f];"
            % (style, fmt(b), a1, rr, a1, a1 + diff, rr)
        )
    return "".join(out)


def circle(center, r, style="fig", fill="none"):
    return r"\draw[%s] %s circle[radius=%.3f];" % (style, fmt(center), r)


def arc_of(center, r, a1, a2, style="fig"):
    return (r"\draw[%s] %s ++(%.2f:%.3f) arc[start angle=%.2f, end angle=%.2f, radius=%.3f];"
            % (style, fmt(center), a1, r, a1, a2, r))


def on_circle(center, r, deg):
    return (center[0] + r * math.cos(math.radians(deg)),
            center[1] + r * math.sin(math.radians(deg)))


def pic(body, unit_mm=CELL_MM):
    return r"""\begin{tikzpicture}[x=%.4fcm,y=%.4fcm]
%s
%s
\end{tikzpicture}""" % (unit_mm / 10.0, unit_mm / 10.0, TIKZSET, body)


# ---------------------------------------------------------------- реестр
FIGURES = {}


def figure(name, about, klass):
    def deco(fn):
        FIGURES[name] = {"fn": fn, "about": about, "class": klass}
        return fn
    return deco


def _tri(params):
    """Вершины треугольника A, B, C из параметров (по умолчанию — остроугольный)."""
    pts = params.get("vertices") or [(0, 0), (9, 0), (3.6, 6.2)]
    pts = [tuple(p) for p in pts]
    names = params.get("labels", ["A", "B", "C"])
    if isinstance(names, dict):
        names = [names.get(k, k) for k in "ABC"]
    return pts, names


def _tri_vertex(p, default="C"):
    _, names = _tri(p)
    if "vertex" not in p:
        return "ABC".index(default)
    v = p["vertex"]
    if v in names:
        return list(names).index(v)
    if v in ("A", "B", "C"):
        return "ABC".index(v)
    raise ValueError("Вершины %r нет в треугольнике: %s" % (v, ", ".join(map(str, names))))


# ---------------------------------------------------------------- 7 класс
@figure("triangle", "Произвольный треугольник с буквами вершин, можно с отметками", "7")
def f_triangle(p):
    pts, nm = _tri(p)
    body = poly(pts, close=True)
    if p.get("dots", True):
        body += dots(pts)
    if p.get("ticks"):
        for t in p["ticks"]:
            i, j, n = t
            body += ticks(pts[i], pts[j], n)
    body += vertex_labels(pts, nm)
    return body


@figure("triangle-median", "Треугольник и медиана; params: vertex — из какой вершины, show: false — без медианы", "7")
def f_median(p):
    pts, nm = _tri(p)
    k = _tri_vertex(p)
    a, b = [i for i in range(3) if i != k]
    m = v_mid(pts[a], pts[b])
    body = poly(pts, close=True)
    if p.get("show", True):
        body += line(pts[k], m, "fig")
        body += dots([pts[k], m])
        body += ticks(pts[a], m, 1)
        body += ticks(m, pts[b], 1)
    if p.get("show_letters", True):
        body += vertex_labels(pts, nm, k=1.0)
    return body


@figure("triangle-altitude", "Треугольник и высота с прямым углом; params: vertex, show: false — без высоты", "7")
def f_altitude(p):
    pts, nm = _tri(p)
    k = _tri_vertex(p)
    a, b = [i for i in range(3) if i != k]
    base_p, base_q, apex = pts[a], pts[b], pts[k]
    d = v_norm(v_sub(base_q, base_p))
    t = (apex[0] - base_p[0]) * d[0] + (apex[1] - base_p[1]) * d[1]
    foot = v_add(base_p, v_mul(d, t))
    body = poly(pts, close=True)
    if p.get("show", True):
        body += line(apex, foot, "fig")
        nearer = base_q if math.dist(foot, base_q) > math.dist(foot, base_p) else base_p
        body += right_angle(foot, nearer, apex)
        body += dots([apex, foot])
    body += vertex_labels(pts, nm)
    return body


@figure("triangle-bisector", "Треугольник и биссектриса с отметками равных углов; params: vertex, show", "7")
def f_bisector(p):
    pts, nm = _tri(p)
    k = _tri_vertex(p)
    a, b = [i for i in range(3) if i != k]
    apex = pts[k]
    body = poly(pts, close=True)
    if p.get("show", True):
        d1 = v_norm(v_sub(pts[a], apex))
        d2 = v_norm(v_sub(pts[b], apex))
        bis = v_norm(v_add(d1, d2))
        p1, p2 = pts[a], pts[b]
        s = v_sub(p2, p1)
        denom = bis[0] * (-s[1]) - bis[1] * (-s[0])
        if abs(denom) < 1e-9:
            t = 0.5
        else:
            t = ((p1[0] - apex[0]) * (-s[1]) - (p1[1] - apex[1]) * (-s[0])) / denom
        foot = v_add(apex, v_mul(bis, max(t, 0.1)))
        body += line(apex, foot)
        body += angle_mark(apex, pts[a], foot, r=1.5, n=1)
        body += angle_mark(apex, foot, pts[b], r=1.5, n=2)
        body += dots([apex, foot])
    body += vertex_labels(pts, nm)
    return body


@figure("triangle-isosceles", "Равнобедренный треугольник с отметками сторон и углов", "7")
def f_isosceles(p):
    pts = [(-4.5, 0), (4.5, 0), (0, 6.5)]
    nm = p.get("labels", ["A", "B", "C"])
    body = poly(pts, close=True)
    body += ticks(pts[0], pts[2], 1)
    body += ticks(pts[2], pts[1], 1)
    body += angle_mark(pts[0], pts[1], pts[2], r=1.6, n=1)
    body += angle_mark(pts[1], pts[0], pts[2], r=1.6, n=1)
    body += dots(pts)
    body += vertex_labels(pts, nm)
    return body


@figure("triangle-pair", "Два треугольника с отметками равных элементов (признаки равенства)", "7")
def f_pair(p):
    body = ""
    left = [(-11, 0), (-2.5, 0), (-7.5, 6)]
    right = [(1.5, 0), (10.5, 0), (4.4, 6.3)]
    body += poly(left, close=True)
    body += poly(right, close=True)
    body += ticks(left[0], left[1], 2)
    body += ticks(right[0], right[1], 2)
    body += ticks(left[1], left[2], 1)
    body += ticks(right[1], right[2], 1)
    body += angle_mark(left[1], left[0], left[2], r=1.5, n=1)
    body += angle_mark(right[1], right[0], right[2], r=1.5, n=1)
    body += dots(left + right)
    body += vertex_labels(left, ["A", "B", "C"])
    body += vertex_labels(right, ["A_1", "B_1", "C_1"])
    return body


# --- универсальный чертёж из точек -------------------------------------
def _sk_point(pts, spec):
    """Точка по описанию: mid[P,Q], foot[P,A,B], bis[V,A,B]."""
    if "mid" in spec:
        a, b = spec["mid"]
        return v_mid(pts[a], pts[b])
    if "foot" in spec:
        pn, a, b = spec["foot"]
        P, A, B = pts[pn], pts[a], pts[b]
        d = v_norm(v_sub(B, A))
        t = (P[0] - A[0]) * d[0] + (P[1] - A[1]) * d[1]
        return v_add(A, v_mul(d, t))
    if "bis" in spec:
        v, a, b = spec["bis"]
        V = pts[v]
        d = v_norm(v_add(v_norm(v_sub(pts[a], V)), v_norm(v_sub(pts[b], V))))
        A, B = pts[a], pts[b]
        s = v_sub(B, A)
        den = d[0] * (-s[1]) - d[1] * (-s[0])
        if abs(den) < 1e-9:
            return v_mid(A, B)
        t = ((A[0] - V[0]) * (-s[1]) - (A[1] - V[1]) * (-s[0])) / den
        return v_add(V, v_mul(d, t))
    raise KeyError(spec)


def _sk_points(p):
    raw = p.get("points") or {}
    pts = {}
    for name, val in raw.items():
        if not isinstance(val, dict):
            pts[name] = (float(val[0]), float(val[1]))
    pending = {k: v for k, v in raw.items() if isinstance(v, dict)}
    for _ in range(4):
        left = {}
        for name, spec in pending.items():
            try:
                pts[name] = _sk_point(pts, spec)
            except KeyError:
                left[name] = spec
        if not left:
            break
        pending = left
    return pts


@figure("sketch", "Универсальный чертёж: точки, отрезки, отметки равных сторон и углов", "7")
def f_sketch(p):
    """Чертёж по точкам.

    points  — {"A": [x, y], "D": {"mid": ["B", "C"]}}  (1 единица = клетка)
    segments— [["A","B"], ["B","C","dashed"]]
    ticks   — [["A","B",2]]   две чёрточки на отрезке AB
    arcs    — [["A","B","C",1]]  дуги равных углов при вершине A
    right   — [["M","A","C"]]  знак прямого угла
    groups  — [["A","B"],["A_1","B_1"]] подписи уходят наружу от своей группы
    labels  — {"O": [0.4,-0.8]}  сдвиг отдельной подписи
    """
    pts = _sk_points(p)
    if not pts:  # без точек рисуем учебный треугольник, чтобы вызывать без параметров
        pts = {"A": (0.0, 0.0), "B": (8.0, 0.0), "C": (3.0, 5.5)}
        p = dict(p, segments=p.get("segments") or [["A", "B"], ["B", "C"], ["C", "A"]])
    body = ""
    for seg in p.get("segments", []):
        st = {"thin": "thinfig", "dashed": "dashfig"}.get(
            seg[2] if len(seg) > 2 else "", "fig")
        body += line(pts[seg[0]], pts[seg[1]], st)
    for t in p.get("ticks", []):
        body += ticks(pts[t[0]], pts[t[1]], int(t[2]) if len(t) > 2 else 1)
    for a in p.get("arcs", []):
        body += angle_mark(pts[a[0]], pts[a[1]], pts[a[2]],
                           r=float(a[4]) if len(a) > 4 else 1.5,
                           n=int(a[3]) if len(a) > 3 else 1)
    for r in p.get("right", []):
        body += right_angle(pts[r[0]], pts[r[1]], pts[r[2]],
                            s=float(r[3]) if len(r) > 3 else 1.15)
    d = p.get("dots", True)
    if d:
        names = list(pts) if d is True else d
        body += dots([pts[n] for n in names])
    for t in p.get("texts", []):  # подписи величин: [x, y, "50°", "1"]
        body += label((t[0], t[1]), t[2],
                      anchor=t[3] if len(t) > 3 else None)
    if p.get("labels") is not False:
        shifts = p.get("labels") if isinstance(p.get("labels"), dict) else {}
        skip = set(p.get("hide_labels", []))
        gap = float(p.get("label_gap", 0.62))
        for g in (p.get("groups") or [list(pts)]):
            gp = [pts[n] for n in g if n in pts]
            if not gp:
                continue
            cx = sum(q[0] for q in gp) / len(gp)
            cy = sum(q[1] for q in gp) / len(gp)
            for n in g:
                if n in skip:
                    continue
                txt = n if n.startswith("$") else "$%s$" % n
                if n in shifts:
                    body += label(pts[n], txt, shift=tuple(shifts[n]))
                else:
                    dr = v_norm(v_sub(pts[n], (cx, cy)))
                    body += label(pts[n], txt, shift=v_mul(dr, gap))
    return body


@figure("parallel-secant", "Две параллельные прямые и секущая: восемь углов", "7")
def f_parallel(p):
    y1, y2 = 0.0, 6.0
    body = line((-9, y1), (9, y1))
    body += line((-9, y2), (9, y2))
    body += ticks((6.2, y1), (6.8, y1), 1)
    body += ticks((6.2, y2), (6.8, y2), 1)
    # секущая
    sx1, sx2 = -4.4, 2.6
    a = (sx1, y1 - 2.2)
    b = (sx2, y2 + 2.2)
    body += line(a, b)
    names = p.get("names", ["a", "b"])
    body += label((-9.9, y1), names[0], anchor="east")
    body += label((-9.9, y2), names[1], anchor="east")
    if p.get("numbered", True):
        # точки пересечения
        t1 = (-4.4 + (y1 - (y1 - 2.2)) / (2.2 + 2.2) * 0, y1)
        # пересечение секущей с прямыми считаем аналитически
        def inter(y):
            t = (y - a[1]) / (b[1] - a[1])
            return (a[0] + t * (b[0] - a[0]), y)
        p1, p2 = inter(y1), inter(y2)
        body += dots([p1, p2])
        # номера углов: 1,2 сверху-слева/справа у нижней прямой, и т.д.
        nums = [
            (p1, (-1.55, 1.15), "1"), (p1, (1.15, 1.15), "2"),
            (p1, (1.15, -1.2), "3"), (p1, (-1.6, -1.2), "4"),
            (p2, (-1.6, 1.15), "5"), (p2, (1.15, 1.15), "6"),
            (p2, (1.15, -1.2), "7"), (p2, (-1.6, -1.2), "8"),
        ]
        for base, off, txt in nums:
            body += label(base, txt, shift=off)
    return body


@figure("perpendicular", "Пересекающиеся прямые и прямой угол", "7")
def f_perp(p):
    body = line((-8, 0), (8, 0))
    body += line((0, -4.5), (0, 4.5))
    body += right_angle((0, 0), (2.2, 0), (0, 2.2), s=1.15)
    if p.get("labels", True):
        body += dots([(0, 0)])
        body += label((0, 0), "M", shift=(-0.5, -0.85), anchor="north east")
        body += label((-7.6, 0), "a", anchor="south")
        body += label((0, 4.2), "b", anchor="west")
    return body


@figure("angle-bisector", "Угол и его биссектриса", "7")
def f_angle_bis(p):
    o = (0, 0)
    a = v_mul(v_norm((math.cos(math.radians(-12)), math.sin(math.radians(-12)))), 7.2)
    b = v_mul(v_norm((math.cos(math.radians(48)), math.sin(math.radians(48)))), 6.4)
    d1 = v_norm(a)
    d2 = v_norm(b)
    bis = v_mul(v_norm(v_add(d1, d2)), 7.8)
    body = line(o, a, "fig")
    body += line(o, b, "fig")
    body += line(o, v_add(o, bis), "fig")
    body += arc_of(o, 1.9, angle_of(o, a), angle_of(o, v_add(o, bis)), "thinfig")
    body += arc_of(o, 1.9, angle_of(o, v_add(o, bis)), angle_of(o, b), "thinfig")
    body += dots([o])
    body += label(o, p.get("vertex_label", "O"), shift=(-1.1, -1.15), anchor="north east")
    body += label(a, "A", anchor="west")
    body += label(b, "B", anchor="east")
    body += label(v_add(o, bis), "L", anchor="south west")
    return body


@figure("circle-terms", "Окружность с центром, радиусом, хордой, диаметром", "7")
def f_circle_terms(p):
    o = (0, 0)
    r = 5.0
    body = circle(o, r)
    body += dots([o])
    if p.get("radius", True):
        d = on_circle(o, r, 28)
        body += line(o, d)
        body += label(v_mul(d, 0.5), p.get("radius_label", "R"), shift=(-0.35, 0.65), anchor="south")
    if p.get("chord", True):
        c1 = on_circle(o, r, 162)
        c2 = on_circle(o, r, 228)
        body += line(c1, c2)
        body += dots([c1, c2])
        cl = p.get("chord_labels", ["A", "B"])
        body += outward_label(o, c1, cl[0])
        body += outward_label(o, c2, cl[1])
    if p.get("diameter", True):
        d1 = on_circle(o, r, 105)
        d2 = on_circle(o, r, 285)
        body += line(d1, d2, "dashfig")
        body += dots([d1, d2])
        dl = p.get("diameter_labels", ["M", "N"])
        body += outward_label(o, d1, dl[0])
        body += outward_label(o, d2, dl[1])
    body += label(o, p.get("center_label", "O"), shift=(0.35, -1.1), anchor="north west")
    return body


# ---------------------------------------------------------------- 8 класс
@figure("parallelogram", "Параллелограмм с диагоналями и точкой пересечения", "8")
def f_parallelogram(p):
    pts = [(0, 0), (10, 0), (12.6, 5.4), (2.6, 5.4)]
    nm = p.get("labels", ["A", "B", "C", "D"])
    body = poly(pts, close=True)
    if p.get("diagonals", True):
        body += line(pts[0], pts[2], "thinfig")
        body += line(pts[1], pts[3], "thinfig")
        o = ((pts[0][0] + pts[2][0]) / 2, (pts[0][1] + pts[2][1]) / 2)
        body += dots([o])
        body += label(o, "O", shift=(-0.3, 0.75), anchor="south east")
    body += dots(pts)
    body += vertex_labels(pts, nm)
    return body


@figure("trapezoid", "Трапеция: основания, высота, средняя линия", "8")
def f_trapezoid(p):
    pts = [(0, 0), (11, 0), (8.4, 5.4), (2.6, 5.4)]
    nm = p.get("labels", ["A", "B", "C", "D"])
    body = poly(pts, close=True)
    if p.get("height", True):
        foot = (2.6, 0)
        body += line(pts[3], foot, "thinfig")
        body += right_angle(foot, pts[1], pts[3], s=0.95)
    if p.get("midline", True):
        m1 = v_mid(pts[0], pts[3])
        m2 = v_mid(pts[1], pts[2])
        body += line(m1, m2, "thinfig")
    body += dots(pts)
    body += vertex_labels(pts, nm)
    return body


@figure("inscribed-angle", "Центральный и вписанный угол на одну дугу", "8")
def f_inscribed(p):
    o = (0, 0)
    r = 5.0
    a = on_circle(o, r, 216)
    c = on_circle(o, r, -36)
    b = on_circle(o, r, 104)
    body = circle(o, r)
    body += line(a, c, "fig")
    body += line(b, a)
    body += line(b, c)
    body += line(o, a, "thinfig")
    body += line(o, c, "thinfig")
    body += dots([o, a, b, c])
    body += label(o, "O", shift=(-0.15, 0.5), anchor="south east")
    body += outward_label(o, a, "A")
    body += outward_label(o, b, "B")
    body += outward_label(o, c, "C")
    if p.get("marks", True):
        body += angle_mark(b, a, c, r=1.05, n=1)
        body += angle_mark(o, a, c, r=1.05, n=2)
    return body


@figure("inscribed-angle-blank", "Хорды без обозначения углов — ученик достраивает сам", "8")
def f_inscribed_blank(p):
    o = (0, 0)
    r = 5.0
    a = on_circle(o, r, 205)
    c = on_circle(o, r, -25)
    b = on_circle(o, r, 100)
    body = circle(o, r)
    body += line(b, a)
    body += line(b, c)
    body += line(a, c, "thinfig")
    body += dots([o, a, b, c])
    body += label(o, "O", anchor="south east", shift=(0.1, 0.2))
    body += outward_label(o, a, "A")
    body += outward_label(o, b, "B")
    body += outward_label(o, c, "C")
    return body


@figure("similar-triangles", "Два подобных треугольника с отметками", "8")
def f_similar(p):
    small = [(0, 0), (5.2, 0), (2.0, 4.0)]
    big = [(11.6, 0), (18.0, 0), (16.2, 5.1)]
    body = poly(small, close=True)
    body += poly(big, close=True)
    body += ticks(small[0], small[1], 1)
    body += ticks(big[0], big[1], 1)
    body += angle_mark(small[0], small[1], small[2], r=1.2, n=1)
    body += angle_mark(big[0], big[1], big[2], r=1.4, n=1)
    body += dots(small + big)
    body += vertex_labels(small, ["A", "B", "C"])
    body += vertex_labels(big, ["A_1", "B_1", "C_1"])
    return body


@figure("right-triangle", "Прямоугольный треугольник с катетами и гипотенузой", "8")
def f_right(p):
    pts = [(0, 0), (8.0, 0), (0, 5.4)]
    nm = p.get("labels", ["A", "B", "C"])
    body = poly(pts, close=True)
    body += right_angle(pts[0], pts[1], pts[2], s=1.2)
    if p.get("sides", True):
        nm_s = p.get("names", ["a", "b", "c"])
        body += label(v_mid(pts[0], pts[1]), nm_s[0], shift=(0, -1.15))
        body += label(v_mid(pts[0], pts[2]), nm_s[1], shift=(-1.35, 0))
        mid_h = v_mid(pts[1], pts[2])
        nrm = v_norm(v_sub(pts[1], pts[2]))
        out = (nrm[1], -nrm[0])
        if out[0] < 0 or (out[0] == 0 and out[1] < 0):
            out = v_mul(out, -1)
        body += label(v_add(mid_h, v_mul(out, 1.15)), nm_s[2], anchor="west")
    body += dots(pts)
    body += vertex_labels(pts, nm)
    return body


@figure("midline", "Треугольник и средняя линия", "8")
def f_midline(p):
    pts, nm = _tri(p)
    m1 = v_mid(pts[0], pts[1])
    m2 = v_mid(pts[1], pts[2])
    body = poly(pts, close=True)
    body += line(m1, m2, "fig")
    body += ticks(pts[0], m1, 1)
    body += ticks(m1, pts[1], 1)
    body += ticks(pts[1], m2, 2)
    body += ticks(m2, pts[2], 2)
    body += dots(pts + [m1, m2])
    body += vertex_labels(pts, nm)
    mn = p.get("midpoint_labels", ["M", "N"])
    if mn:
        body += vertex_labels([m1, m2], mn, shifts=[(0.0, -0.95), (1.15, 0.45)])
    return body


@figure("coordinate-plane", "Координатная плоскость: оси, сетка, отмеченные точки", "7")
def f_plane(p):
    xr = int(p.get("x", 8))
    yr = int(p.get("y", 6))
    body = []
    for gx in range(-xr, xr + 1):
        body.append(line((gx, -yr), (gx, yr), "gridline"))
    for gy in range(-yr, yr + 1):
        body.append(line((-xr, gy), (xr, gy), "gridline"))
    body = "".join(body)
    body += r"\draw[arr] %s -- %s;" % (fmt((-xr - 0.6, 0)), fmt((xr + 0.9, 0)))
    body += r"\draw[arr] %s -- %s;" % (fmt((0, -yr - 0.6)), fmt((0, yr + 0.9)))
    body += label((xr + 0.6, 0.0), "x", anchor="south west", style="lbl")
    body += label((0.0, yr + 0.75), "y", anchor="south west", style="lbl")
    body += label((-0.45, -0.45), "O", anchor="north east", style="lbl")
    for i in range(-xr, xr + 1):
        if i:
            body += line((i, 0), (i, -0.28), "thinfig")
    for i in range(-yr, yr + 1):
        if i:
            body += line((0, i), (-0.28, i), "thinfig")
    # подписи единиц: только 1 и -1, чтобы не забивать клетку
    body += label((1, -0.95), "1", style="lbl")
    body += label((-1.35, 0.55), "-1", style="lbl")
    for pt in p.get("points", []):
        x, y = pt[0], pt[1]
        body += dots([(x, y)])
        nm = pt[2] if len(pt) > 2 else ""
        if nm:
            body += label((x, y), nm, shift=(0.55, 0.55), anchor="south west")
    return body


@figure("function-graph", "График функции на координатной плоскости", "8")
def f_graph(p):
    expr = p.get("expr", "x^2/2 - 2")
    xmin = float(p.get("xmin", -4))
    xmax = float(p.get("xmax", 4))
    xr = int(p.get("x", 6))
    yr = int(p.get("y", 6))
    pts = []
    n = 240
    safe_env = {"x": 0.0, "sin": math.sin, "cos": math.cos, "sqrt": math.sqrt,
                "abs": abs, "pi": math.pi}
    for i in range(n + 1):
        xv = xmin + (xmax - xmin) * i / n
        env = dict(safe_env)
        env["x"] = xv
        try:
            yv = eval(expr.replace("^", "**"), {"__builtins__": {}}, env)  # noqa: S307
        except Exception:
            continue
        if isinstance(yv, complex) or yv is None:
            continue
        if abs(yv) > yr + 3:
            continue
        pts.append((xv, yv))
    body = f_plane({"x": xr, "y": yr})
    if len(pts) > 1:
        path = " -- ".join(fmt(q) for q in pts)
        body += r"\draw[fig] %s;" % path
    return body


# --- построения циркулем и линейкой --------------------------------------
def _bb(x1, y1, x2, y2):
    """Жёсткая рамка чертежа: место вокруг фигуры остаётся для циркуля."""
    return r"\useasboundingbox %s rectangle %s;" % (fmt((x1, y1)), fmt((x2, y2)))


def _arcs_at(center, r, angs, span=24.0, style="thinfig"):
    """Короткие дуги радиуса r с центром center около заданных направлений."""
    return "".join(arc_of(center, r, a - span / 2.0, a + span / 2.0, style) for a in angs)


@figure("segment-midpoint", "Отрезок для построения его середины (вокруг место для дуг)", "7")
def f_segment_midpoint(p):
    a = tuple(p.get("a", [0.0, 0.0]))
    b = tuple(p.get("b", [8.0, 0.0]))
    la, lb = p.get("labels", ["A", "B"])
    pad = float(p.get("pad", 4.4))
    d = v_norm(v_sub(b, a))
    n = v_perp(d)
    corners = [v_add(base, v_add(v_mul(d, 1.3 * s1), v_mul(n, pad * s2)))
               for base in (a, b) for s1 in (-1, 1) for s2 in (-1, 1)]
    body = _bb(min(q[0] for q in corners), min(q[1] for q in corners),
               max(q[0] for q in corners), max(q[1] for q in corners))
    body += line(a, b, "fig") + dots([a, b])
    body += label(v_add(a, v_add(v_mul(d, -0.62), v_mul(n, -0.82))), la)
    body += label(v_add(b, v_add(v_mul(d, 0.62), v_mul(n, -0.82))), lb)
    return body


@figure("angle-given", "Угол для построения биссектрисы (вокруг место для дуг)", "7")
def f_angle_given(p):
    o = tuple(p.get("o", [0.0, 0.0]))
    d1 = float(p.get("deg1", 0.0))
    d2 = float(p.get("deg2", 60.0))
    L = float(p.get("len", 9.0))
    la, lb, lo = p.get("labels", ["A", "B", "O"])
    u1 = (math.cos(math.radians(d1)), math.sin(math.radians(d1)))
    u2 = (math.cos(math.radians(d2)), math.sin(math.radians(d2)))
    a = v_add(o, v_mul(u1, L))
    b = v_add(o, v_mul(u2, L))
    pts = [o, a, b]
    body = _bb(min(q[0] for q in pts) - 1.6, min(q[1] for q in pts) - 1.6,
               max(q[0] for q in pts) + 1.6, max(q[1] for q in pts) + 1.6)
    body += line(o, a, "fig") + line(o, b, "fig") + dots([o])
    bis = v_norm(v_add(u1, u2))
    body += label(v_add(o, v_mul(bis, -1.25)), lo)
    body += label(v_add(a, v_mul(u1, 0.62)), la)
    body += label(v_add(b, v_mul(u2, 0.62)), lb)
    return body


@figure("midpoint-step", "Построение середины отрезка: шаг 1–4 последовательно", "7")
def f_midpoint_step(p):
    step = int(p.get("step", 1))
    L = float(p.get("len", 8.0))
    a = (0.0, 0.0)
    b = (L, 0.0)
    r = float(p.get("r", 0.675 * L))
    hh = math.sqrt(max(r * r - (L / 2.0) ** 2, 0.01))
    ang = math.degrees(math.atan2(hh, L / 2.0))
    P = (L / 2.0, hh)
    Q = (L / 2.0, -hh)
    M = (L / 2.0, 0.0)
    pad = hh + 1.2
    body = _bb(-1.35, -pad, L + 1.35, pad)
    body += line(a, b, "fig") + dots([a, b])
    body += label(a, "A", style="lblb", shift=(-0.66, -0.78))
    body += label(b, "B", style="lblb", shift=(0.66, -0.78))
    if step >= 2:
        body += _arcs_at(a, r, [ang, -ang], 24)
    if step >= 3:
        body += _arcs_at(b, r, [180.0 - ang, 180.0 + ang], 24)
        body += dots([P, Q])
        body += label(P, "P", style="lblb", shift=(1.0, 0.05))
        body += label(Q, "Q", style="lblb", shift=(1.0, -0.05))
    if step >= 4:
        body += line((L / 2.0, -pad + 0.25), (L / 2.0, pad - 0.25), "fig")
        body += dots([M])
        body += label(M, "M", style="lblb", shift=(0.58, -0.78))
        body += ticks(a, M, 1)
        body += ticks(M, b, 1)
    return body


@figure("bisector-step", "Построение биссектрисы угла: шаг 1–4 последовательно", "7")
def f_bisector_step(p):
    step = int(p.get("step", 1))
    L = float(p.get("len", 9.0))
    d1 = float(p.get("deg1", 0.0))
    d2 = float(p.get("deg2", 60.0))
    o = (0.0, 0.0)
    u1 = (math.cos(math.radians(d1)), math.sin(math.radians(d1)))
    u2 = (math.cos(math.radians(d2)), math.sin(math.radians(d2)))
    a = v_mul(u1, L)
    b = v_mul(u2, L)
    r = float(p.get("r", 0.5 * L))
    M = v_mul(u1, r)
    N = v_mul(u2, r)
    C = v_add(M, N)
    bis = v_norm(C)
    E = v_mul(bis, L)
    pts = [o, a, b, C, E]
    body = _bb(min(q[0] for q in pts) - 1.6, min(q[1] for q in pts) - 1.6,
               max(q[0] for q in pts) + 1.6, max(q[1] for q in pts) + 1.6)
    body += line(o, a, "fig") + line(o, b, "fig") + dots([o])
    body += label(v_add(o, v_mul(bis, -1.3)), "O", style="lblb")
    body += label(v_add(a, v_mul(u1, 0.68)), "A", style="lblb")
    body += label(v_add(b, v_mul(u2, 0.68)), "B", style="lblb")
    if step >= 2:
        body += arc_of(o, r, d1, d2, "thinfig")
        body += dots([M, N])
        body += label(v_add(M, v_mul(v_perp(u1), -0.84)), "M", style="lblb")
        body += label(v_add(N, v_mul(v_perp(u2), 0.84)), "N", style="lblb")
    if step >= 3:
        body += _arcs_at(M, r, [d2], 52)
        body += _arcs_at(N, r, [d1], 52)
        body += dots([C])
        body += label(v_add(C, v_mul(v_perp(bis), 1.9)), "C", style="lblb")
    if step >= 4:
        body += line(o, E, "fig")
        body += dots([C])
        body += angle_mark(o, M, C, r=1.9, n=1)
        body += angle_mark(o, C, N, r=1.9, n=1)
    return body


# gridline — отдельный тонкий стиль для сетки координатной плоскости
EXTRA_SET = r"""\tikzset{gridline/.style={draw=black!55, line width=0.28pt}}"""


NODE_RE = re.compile(r"\\node\[[^\]]*\] at .*? \{(.*?)\};")


def clean_label(text):
    text = str(text).strip()
    if len(text) >= 2 and text.startswith("$") and text.endswith("$"):
        text = text[1:-1]
    return text


def tikz_labels(body):
    return [clean_label(m.group(1)) for m in NODE_RE.finditer(body)]


NATIVE_LABELS = {
    "triangle": "ABC", "triangle-median": "ABC", "triangle-altitude": "ABC",
    "triangle-bisector": "ABC", "triangle-isosceles": "ABC",
    "right-triangle": "ABC", "midline": "ABC",
    "parallelogram": "ABCD", "trapezoid": "ABCD",
    "segment-midpoint": "AB", "angle-given": "ABO",
}


def relabel_body(body, mapping):
    mapping = {clean_label(k): v for k, v in mapping.items()}
    def replace_node(m):
        old = clean_label(m.group(1))
        if old not in mapping:
            return m.group(0)
        generated = label((0, 0), str(mapping[old]))
        inner = NODE_RE.search(generated).group(1)
        a = m.start(1) - m.start(0)
        b = m.end(1) - m.start(0)
        return m.group(0)[:a] + inner + m.group(0)[b:]
    return NODE_RE.sub(replace_node, body)


def tikz_source(name, params, unit_mm=CELL_MM):
    if name not in FIGURES:
        raise SystemExit("Нет такой фигуры: %s\nЕсть: %s" % (name, ", ".join(sorted(FIGURES))))
    params = dict(params or {})
    # Общее переименование: {"rename": {"O": "S", "A": "K"}}
    rename = dict(params.get("rename") or {})
    generic = None
    if name in NATIVE_LABELS:
        if isinstance(params.get("labels"), dict):
            given = params["labels"]
            params["labels"] = [given.get(k, k) for k in NATIVE_LABELS[name]]
    elif name not in ("sketch", "perpendicular") and isinstance(params.get("labels"), (dict, list)):
        generic = params.pop("labels")
    if name == "circle-terms" and isinstance(params.get("center"), str):
        params.setdefault("center_label", params["center"])
    body = FIGURES[name]["fn"](params)
    if generic is not None:
        if isinstance(generic, dict):
            mapping = generic
        elif name == "circle-terms":
            if len(generic) > 3:
                raise ValueError("circle-terms: labels — [конец хорды, конец хорды, центр] или объект")
            mapping = dict(zip(("A", "B", "O"), generic))
        else:
            defaults = []
            for text in tikz_labels(body):
                if re.fullmatch(r"[A-Z](?:_(?:\{[^}]+\}|[A-Za-z0-9]+))?'*", text) and text not in defaults:
                    defaults.append(text)
            mapping = dict(zip(defaults, generic))
        body = relabel_body(body, mapping)
    if rename:
        body = relabel_body(body, rename)
    src = PREAMBLE + EXTRA_SET + "\n" + pic(body, unit_mm) + "\n\\end{document}\n"
    return src.replace("@@FONT@@", main_font())


# ---------------------------------------------------------------- сборка
HERE = Path(__file__).resolve().parent


def find_tectonic():
    """Tectonic: переменная TECTONIC_BIN, PATH, папка навыка, Тех/tectonic проекта и его родителей."""
    cands = []
    if os.environ.get("TECTONIC_BIN"):
        cands.append(Path(os.environ["TECTONIC_BIN"]))
    w = shutil.which("tectonic")
    if w:
        cands.append(Path(w))
    for base in (HERE, HERE.parent):
        cands += [base / "tectonic" / n for n in ("tectonic.exe", "tectonic")]
    cwd = Path.cwd().resolve()
    for folder in (cwd, *cwd.parents):
        for sub in ("Тех/tectonic", "output/Тех/tectonic", "tectonic"):
            cands += [folder / sub / n for n in ("tectonic.exe", "tectonic")]
        if folder == Path.home().resolve():
            break
    for c in cands:
        if c.is_file():
            return str(c)
    return None


def main_font():
    """Times New Roman есть в Windows; иначе метрически близкий Liberation Serif; иначе TeX Gyre Termes из Tectonic."""
    try:
        from matplotlib import font_manager  # noqa: F401
    except Exception:
        pass
    import subprocess as sp
    names = ""
    if shutil.which("fc-list"):
        names = sp.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    elif os.name == "nt":
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if (fonts / "times.ttf").is_file():
            return "Times New Roman"
    if "Times New Roman" in names:
        return "Times New Roman"
    if os.name == "nt":
        return "Times New Roman"
    if "Liberation Serif" in names:
        return "Liberation Serif"
    return "TeX Gyre Termes"


def tectonic_cmd(tex_name):
    exe = find_tectonic()
    if not exe:
        raise RuntimeError(
            "Не найден Tectonic. Агент может скачать его сам: python render_figure.py fetch-tectonic "
            "(в папку Тех/tectonic проекта). Для простых чертежей без LaTeX есть geometry.py.")
    return [exe, "--keep-logs", "--print", tex_name]


def _run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("%s\n%s\n%s" % (" ".join(cmd[-3:]), p.stdout[-2500:], p.stderr[-1500:]))
    return p


def render(name, params=None, out_prefix=None, dpi=600, unit_mm=CELL_MM):
    """Собрать чертёж. Возвращает dict с путями svg/png и размерами в мм."""
    tmp = tempfile.mkdtemp(prefix="geofig-")
    try:
        tex = Path(tmp) / "fig.tex"
        tex.write_text(tikz_source(name, params, unit_mm), encoding="utf-8")
        _run(tectonic_cmd("fig.tex"), tmp)
        pdf = Path(tmp) / "fig.pdf"
        if not pdf.exists():
            raise RuntimeError("xelatex не создал PDF")
        out = {"name": name}
        stem = str(Path(out_prefix or name).resolve())
        w_mm = h_mm = None
        try:
            import fitz
            doc = fitz.open(str(pdf))
            page = doc[0]
            w_mm = page.rect.width / 72.0 * 25.4
            h_mm = page.rect.height / 72.0 * 25.4
            if dpi:
                pix = page.get_pixmap(dpi=dpi, alpha=True)
                png = Path(str(stem) + ".png")
                pix.save(str(png))
                out["png"] = str(png)
        except ImportError:
            pass
        svg = Path(str(stem) + ".svg")
        if shutil.which("dvisvgm"):
            _run(["dvisvgm", "--pdf", "--no-fonts", "--exact-bbox",
                  str(pdf), "-o", str(svg)], tmp)
            out["svg"] = str(svg)
            out["svg_via"] = "dvisvgm"
        elif shutil.which("pdftocairo"):
            _run(["pdftocairo", "-svg", str(pdf), str(svg)], tmp)
            out["svg"] = str(svg)
            out["svg_via"] = "pdftocairo"
        else:
            try:
                import fitz
                doc = fitz.open(str(pdf))
                svg.write_text(doc[0].get_svg_image(text_as_path=True), encoding="utf-8")
                out["svg"] = str(svg)
                out["svg_via"] = "PyMuPDF"
            except Exception:
                pass
        out["w_mm"] = round(w_mm, 2) if w_mm else None
        out["h_mm"] = round(h_mm, 2) if h_mm else None
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- контрольный лист
SHEET_HEAD = r"""\documentclass[10pt]{article}
\usepackage[a4paper,margin=10mm]{geometry}
\usepackage{fontspec}
\usepackage{polyglossia}
\setdefaultlanguage{russian}
\setmainfont{@@FONT@@}
\usepackage{tikz}
\usetikzlibrary{calc,arrows.meta}
%s
\begin{document}
\pagestyle{empty}
""" % EXTRA_SET


def build_sheet(klass=None, out_path="sheet.pdf"):
    names = [n for n, v in FIGURES.items() if (klass is None or v["class"] == str(klass))]
    body = [SHEET_HEAD.replace("@@FONT@@", main_font()), r"\begin{center}\textbf{Чертежи: %s класс}\end{center}\par\medskip" % (klass or "все")]
    body.append(r"\noindent\begin{minipage}{0.30\textwidth}\centering")
    col = 0
    for n in names:
        if col and col % 3 == 0:
            body.append(r"\end{minipage}\hfill\begin{minipage}{0.30\textwidth}\centering")
        src = FIGURES[n]["fn"]({})
        body.append(pic(src, unit_mm=4.0))
        body.append(r"\par{\footnotesize %s}" % n.replace("-", "-"))
        body.append(r"\par\medskip")
        col += 1
    body.append(r"\end{minipage}")
    body.append(r"\end{document}")
    src = "\n".join(body)
    tmp = tempfile.mkdtemp(prefix="geosheet-")
    try:
        (Path(tmp) / "s.tex").write_text(src, encoding="utf-8")
        _run(tectonic_cmd("s.tex"), tmp)
        shutil.copy(Path(tmp) / "s.pdf", out_path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out_path


TECTONIC_RELEASE = "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%400.15.0/"
TECTONIC_FILES = {
    ("win", 64): "tectonic-0.15.0-x86_64-pc-windows-msvc.zip",
    ("mac", 64): "tectonic-0.15.0-x86_64-apple-darwin.tar.gz",
    ("mac", "arm"): "tectonic-0.15.0-aarch64-apple-darwin.tar.gz",
    ("linux", 64): "tectonic-0.15.0-x86_64-unknown-linux-gnu.tar.gz",
    ("linux", "arm"): "tectonic-0.15.0-aarch64-unknown-linux-musl.tar.gz",
}


def fetch_tectonic(dest=None):
    """Скачать Tectonic (один исполняемый файл) в Тех/tectonic проекта. Права администратора не нужны."""
    import platform
    import tarfile
    import urllib.request
    import zipfile
    have = find_tectonic()
    if have:
        return "Tectonic уже есть: %s" % have
    dest = Path(dest) if dest else Path.cwd() / "Тех" / "tectonic"
    dest.mkdir(parents=True, exist_ok=True)
    sysname = "win" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")
    arm = platform.machine().lower() in ("arm64", "aarch64")
    fname = TECTONIC_FILES[(sysname, "arm" if arm else 64)]
    archive = dest / fname
    urllib.request.urlretrieve(TECTONIC_RELEASE + fname, archive)
    exe_name = "tectonic.exe" if sysname == "win" else "tectonic"
    if fname.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if n.endswith(exe_name):
                    (dest / exe_name).write_bytes(z.read(n))
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if m.name.endswith(exe_name):
                    (dest / exe_name).write_bytes(t.extractfile(m).read())
    archive.unlink()
    exe = dest / exe_name
    if not exe.is_file():
        raise RuntimeError("В архиве не найден файл tectonic")
    if sysname != "win":
        exe.chmod(0o755)
    return "Tectonic скачан: %s" % exe


# ---------------------------------------------------------------- подобие, 8 класс
def _out_normal(pp, qq, third):
    """Единичная нормаль к отрезку pq, направленная от третьей точки."""
    m = v_mid(pp, qq)
    d = v_norm(v_sub(qq, pp))
    n = v_perp(d)
    if (m[0] - third[0]) * n[0] + (m[1] - third[1]) * n[1] < 0:
        n = v_mul(n, -1)
    return m, n


def _lb(point, text, style="lblb", anchor=None, shift=(0.0, 0.0)):
    return label(point, text, style=style, anchor=anchor, shift=shift)


def _vlabels(pts, names, shifts):
    out = []
    for pt, nm, off in zip(pts, names, shifts):
        out.append(_lb(pt, nm, shift=off))
    return "".join(out)


def _side_label(pp, qq, third, text, gap=0.75, t=0.5, anchor=None):
    """Подпись длины отрезка снаружи от третьей точки; t — доля длины."""
    if not text:
        return ""
    m, n = _out_normal(pp, qq, third)
    base = (pp[0] + t * (qq[0] - pp[0]), pp[1] + t * (qq[1] - pp[1]))
    return _lb(v_add(base, v_mul(n, gap)), str(text), anchor=anchor)


def _para_mark(pp, qq, third, t=0.5, gap=0.6):
    """Знак параллельности (∥) около отрезка, на доле t его длины."""
    p = (pp[0] + t * (qq[0] - pp[0]), pp[1] + t * (qq[1] - pp[1]))
    m, n = _out_normal(pp, qq, third)
    return _lb(v_add(p, v_mul(n, gap)), r"$\parallel$")


@figure("sim-two-angles", "Два треугольника с двумя равными углами (первый признак)", "8")
def f_sim_two_angles(p):
    A, B, C = (0.0, 0.0), (4.6, 0.0), (1.75, 3.4)
    s = float(p.get("scale", 1.5))
    off = float(p.get("offset", 8.3))
    T = [A, B, C]
    A1, B1, C1 = [(off + x * s, y * s) for (x, y) in T]
    body = poly(T, close=True) + poly([A1, B1, C1], close=True)
    if p.get("dots", False):
        body += dots(T + [A1, B1, C1])
    if p.get("arcs", True):
        body += angle_mark(A, B, C, r=1.1, n=1)
        body += angle_mark(B, A, C, r=1.1, n=2)
        body += angle_mark(A1, B1, C1, r=1.3, n=1)
        body += angle_mark(B1, A1, C1, r=1.3, n=2)
    body += _vlabels(T, ["A", "B", "C"], [(-0.6, -0.35), (0.6, -0.35), (0.2, 0.6)])
    body += _vlabels([A1, B1, C1], ["A_1", "B_1", "C_1"],
                     [(-0.65, -0.45), (0.65, -0.45), (0.2, 0.6)])
    nums = p.get("nums", {})
    body += _side_label(A, B, C, nums.get("ab"), gap=0.7)
    body += _side_label(B, C, A, nums.get("bc"), gap=0.75)
    body += _side_label(A1, B1, C1, nums.get("a1b1"), gap=0.7)
    body += _side_label(B1, C1, A1, nums.get("b1c1"), gap=0.75)
    return body


@figure("sim-parallel-line", "Треугольник с прямой, параллельной стороне (найди x)", "8")
def f_sim_parallel(p):
    A, C, B = (0.0, 0.0), (12.0, 0.0), (3.2, 7.0)
    k = float(p.get("k", 0.75))
    M = (B[0] + k * (A[0] - B[0]), B[1] + k * (A[1] - B[1]))
    N = (B[0] + k * (C[0] - B[0]), B[1] + k * (C[1] - B[1]))
    body = poly([A, B, C], close=True) + line(M, N, "fig")
    if p.get("dots", False):
        body += dots([A, B, C, M, N])
    names = p.get("verts", ["A", "B", "C"])
    body += _vlabels([A, B, C], names, [(-0.6, -0.35), (0.2, 0.6), (0.6, -0.35)])
    body += _lb(M, p.get("name_m", "M"), shift=(-0.65, 0.2))
    body += _lb(N, p.get("name_n", "N"), shift=(0.6, 0.25))
    body += _para_mark(A, C, B, t=0.72, gap=-0.5)
    body += _para_mark(M, N, B, t=0.2, gap=0.45)
    nums = p.get("nums", {})
    body += _side_label(A, M, C, nums.get("am"), gap=0.7, t=0.45)
    body += _side_label(M, B, C, nums.get("mb"), gap=0.7, t=0.4)
    body += _side_label(B, N, A, nums.get("bn"), gap=0.75, t=0.45)
    body += _side_label(N, C, A, nums.get("nc"), gap=0.75, t=0.5)
    body += _side_label(M, N, B, nums.get("mn"), gap=-0.55)
    body += _side_label(A, C, B, nums.get("ac"), gap=0.7)
    return body


@figure("sim-three-sides", "Два треугольника с пропорциональными сторонами (третий признак)", "8")
def f_sim_three_sides(p):
    A, B, C = (0.0, 0.0), (4.1, 0.0), (1.15, 2.7)
    s = float(p.get("scale", 2.0))
    off = float(p.get("offset", 8.3))
    T = [A, B, C]
    A1, B1, C1 = [(off + x * s, y * s) for (x, y) in T]
    body = poly(T, close=True) + poly([A1, B1, C1], close=True)
    for (pp, qq, n) in ((A, B, 1), (B, C, 2), (A, C, 3)):
        body += ticks(pp, qq, n, size=0.42, gap=0.26)
    for (pp, qq, n) in ((A1, B1, 1), (B1, C1, 2), (A1, C1, 3)):
        body += ticks(pp, qq, n, size=0.42, gap=0.26)
    body += _vlabels(T, ["A", "B", "C"], [(-0.6, -0.35), (0.6, -0.35), (0.1, 0.55)])
    body += _vlabels([A1, B1, C1], ["A_1", "B_1", "C_1"],
                     [(-0.65, -0.45), (0.65, -0.45), (0.1, 0.55)])
    nums = p.get("nums", {})
    body += _side_label(A, B, C, nums.get("ab"), gap=0.95, t=0.28)
    body += _side_label(B, C, A, nums.get("bc"), gap=1.0, t=0.74)
    body += _side_label(A, C, B, nums.get("ac"), gap=1.05, t=0.3)
    body += _side_label(A1, B1, C1, nums.get("a1b1"), gap=0.95, t=0.28)
    body += _side_label(B1, C1, A1, nums.get("b1c1"), gap=1.0, t=0.74)
    body += _side_label(A1, C1, B1, nums.get("a1c1"), gap=1.05, t=0.3)
    return body


@figure("sim-vertical", "Два треугольника из пересекающихся отрезков (вертикальные углы)", "8")
def f_sim_vertical(p):
    O = (0.0, 0.0)
    u = (0.906, 0.423)   # направление вправо-вверх
    v = (-0.906, 0.423)  # направление влево-вверх
    ao = float(p.get("ao", 3.0))
    od = float(p.get("od", 6.0))
    co = float(p.get("co", 4.0))
    ob = float(p.get("ob", 8.0))
    sc = float(p.get("scale_c", 1.0))
    A = v_mul(u, ao * sc)
    D = v_mul(u, -od * sc)
    C = v_mul(v, co * sc)
    B = v_mul(v, -ob * sc)
    body = line(A, D) + line(C, B)
    body += line(A, C, "thinfig") + line(D, B, "thinfig")
    body += dots([A, B, C, D, O])
    body += _lb(A, "A", shift=(0.5, 0.35))
    body += _lb(C, "C", shift=(-0.5, 0.35), anchor="east")
    body += _lb(D, "D", shift=(-0.5, -0.3), anchor="east")
    body += _lb(B, "B", shift=(0.5, -0.3))
    body += _lb(O, p.get("name_o", "O"), shift=(-0.55, -0.05), anchor="east")
    body += angle_mark(O, A, C, r=0.72, n=1)
    body += angle_mark(O, D, B, r=0.72, n=1)
    body += angle_mark(A, O, C, r=1.05, n=2)
    body += angle_mark(D, O, B, r=1.05, n=2)
    nums = p.get("nums", {})
    body += _side_label(A, O, C, nums.get("ao"), gap=0.55)
    body += _side_label(O, D, A, nums.get("od"), gap=0.55)
    body += _side_label(C, O, A, nums.get("co"), gap=0.55)
    body += _side_label(O, B, C, nums.get("ob"), gap=0.55)
    body += _side_label(A, C, O, nums.get("ac"), gap=0.5)
    body += _side_label(D, B, O, nums.get("db"), gap=0.5)
    return body


@figure("sim-shadow", "Высота дерева по тени (практико-ориентированная задача)", "8")
def f_sim_shadow(p):
    person_h = float(p.get("person_h", 1.6))
    ground_y = 0.0
    x0, x1 = -1.0, 17.0
    body = line((x0, ground_y), (x1, ground_y), "fig")
    # человек
    px = 2.2
    head = (px, person_h - 0.22)
    body += circle(head, 0.22, "thinfig")
    body += line((px, person_h - 0.44), (px, 0.55), "thinfig")
    body += line((px, 0.55), (px - 0.28, ground_y), "thinfig")
    body += line((px, 0.55), (px + 0.28, ground_y), "thinfig")
    body += line((px, person_h - 0.75), (px - 0.32, person_h - 1.25), "thinfig")
    body += line((px, person_h - 0.75), (px + 0.32, person_h - 1.25), "thinfig")
    body += line((px, person_h), (0.15, ground_y), "dashfig")   # луч солнца
    body += _lb((px + 0.55, person_h * 0.55), p.get("person_label", "1,8 м"), anchor="west")
    body += _lb(((0.15 + px) / 2.0, -0.45), p.get("person_shadow", "2,7 м"))
    # дерево
    tx = 15.2
    trunk_top = 5.0
    body += line((tx - 0.2, ground_y), (tx - 0.2, trunk_top), "thinfig")
    body += line((tx + 0.2, ground_y), (tx + 0.2, trunk_top), "thinfig")
    crown = [(tx - 2.3, trunk_top + 0.1), (tx - 1.1, trunk_top + 1.2),
             (tx, 7.4), (tx + 1.1, trunk_top + 1.2), (tx + 2.3, trunk_top + 0.1)]
    body += poly(crown, "thinfig", close=True)
    body += line((tx, 7.4), (4.6, ground_y), "dashfig")          # луч солнца
    body += line((4.6, ground_y), (tx, ground_y), "fig")
    body += _lb((tx + 2.6, 6.4), p.get("tree_label", "? м"), anchor="west")
    body += _lb(((4.6 + tx) / 2.0, -0.45), p.get("tree_shadow", "12 м"))
    return body


@figure("sim-butterfly", "Бабочка: ∠A = ∠B, AC ∥ BD (разметка учителя)", "8")
def f_sim_butterfly(p):
    O = (0.0, 0.0)
    e = (0.883, 0.470)    # вправо-вверх: A — вниз-влево, B — вверх-вправо
    f = (0.829, -0.559)   # вправо-вниз: C — вверх-влево, D — вниз-вправо
    ao = float(p.get("ao", 5.0))
    bo = float(p.get("bo", 7.5))
    co = float(p.get("co", 4.0))
    do = float(p.get("do", 6.0))
    sc = float(p.get("scale_c", 0.72))
    A = v_mul(e, -ao * sc)
    B = v_mul(e, bo * sc)
    C = v_mul(f, -co * sc)
    D = v_mul(f, do * sc)
    body = line(A, B) + line(C, D)
    body += line(A, C, "thinfig") + line(B, D, "thinfig")
    body += dots([A, B, C, D, O])
    body += _lb(A, "A", shift=(-0.55, -0.4), anchor="east")
    body += _lb(C, "C", shift=(-0.5, 0.4), anchor="east")
    body += _lb(B, "B", shift=(0.45, 0.45))
    body += _lb(D, "D", shift=(0.5, -0.35), anchor="west")
    body += _lb(O, "O", shift=(-0.5, 0.0), anchor="east")
    if p.get("arcs", True):
        body += angle_mark(A, B, C, r=1.15, n=2)
        body += angle_mark(B, A, D, r=1.15, n=2)
    if p.get("vert", False):
        body += angle_mark(O, A, C, r=0.8, n=1)
        body += angle_mark(O, B, D, r=0.8, n=1)
    return body


@figure("sim-lamp", "Фонарь на столбе и тень человека (практико-ориентированная задача)", "8")
def f_sim_lamp(p):
    ground_y = 0.0
    body = line((-2.2, ground_y), (17.2, ground_y), "fig")
    sx = 15.0
    top = 6.7
    body += line((sx - 0.22, ground_y), (sx - 0.22, top), "thinfig")
    body += line((sx + 0.22, ground_y), (sx + 0.22, top), "thinfig")
    body += circle((sx, top + 0.35), 0.3, "fig")
    px = 4.0
    ph = 2.2
    body += circle((px, ph - 0.22), 0.22, "thinfig")
    body += line((px, ph - 0.44), (px, 0.55), "thinfig")
    body += line((px, 0.55), (px - 0.28, ground_y), "thinfig")
    body += line((px, 0.55), (px + 0.28, ground_y), "thinfig")
    body += line((px, ph - 0.75), (px - 0.32, ph - 1.25), "thinfig")
    body += line((px, ph - 0.75), (px + 0.32, ph - 1.25), "thinfig")
    lamp = (sx, top + 0.35)
    slope = (lamp[1] - ph) / (lamp[0] - px)
    x_sh = px - ph / slope
    body += line(lamp, (x_sh, ground_y), "dashfig")
    body += line((x_sh, ground_y), (px, ground_y), "fig")
    body += _lb((px + 0.55, ph * 0.55), p.get("person_label", "1,7 м"), anchor="west")
    body += _lb((sx + 0.7, top + 0.1), p.get("lamp_label", "5,1 м"), anchor="west")
    body += _lb(((px + sx) / 2.0, -0.5), p.get("dist_label", "8 м"))
    body += _lb(((x_sh + px) / 2.0, -0.5), p.get("shadow_label", "? м"))
    return body


@figure("sim-projector", "Проектор и два экрана: подобные треугольники", "8")
def f_sim_projector(p):
    P = (1.1, 2.4)
    ax, bx = 4.8, 12.8
    topA, botA = 3.2, 1.6
    topB, botB = 4.8, 0.0
    body = ""
    body += line(P, (bx, topB), "dashfig")
    body += line(P, (bx, botB), "dashfig")
    body += line((ax, botA), (ax, topA), "fig")
    body += line((bx, botB), (bx, topB), "fig")
    body += poly([(P[0] - 0.6, P[1] - 0.3), (P[0], P[1] - 0.3),
                  (P[0], P[1] + 0.3), (P[0] - 0.6, P[1] + 0.3)], "fig", close=True)
    body += _lb((ax - 0.45, topA + 0.55), p.get("a_name", "A"))
    body += _lb((bx, topB), p.get("b_name", "B"), shift=(0.35, 0.55))
    body += _lb((ax + 0.25, (topA + botA) / 2.0), p.get("a_h", "80 см"), anchor="west")
    body += _lb((bx - 0.3, (topB + botB) / 2.0), p.get("b_h", "240 см"), anchor="east")
    body += _lb(((P[0] + ax) / 2.0, -0.55), p.get("a_d", "250 см"))
    body += _lb(((P[0] + bx) / 2.0, -1.25), p.get("b_d", "? см"))
    return body


@figure("sim-river", "Ширина реки: подобные треугольники ACD и ABM", "8")
def f_sim_river(p):
    A = (0.0, 0.0)
    C = (0.0, 6.0)
    B = (0.0, 1.5)
    M = (2.0, 0.0)
    D = (8.0, 0.0)
    body = ""
    for yy in (2.9, 3.6, 4.3, 5.0, 5.7):
        pts = [(-0.9 + 0.12 * i, yy + 0.1 * math.sin(i * 1.3)) for i in range(0, 32)]
        body += poly(pts, "thinfig")
    body += line(A, C) + line(A, D) + line(C, D) + line(B, M)
    body += dots([A, B, C, M, D])
    body += _lb(A, "A", shift=(-0.6, -0.35), anchor="east")
    body += _lb(B, "B", shift=(-0.55, 0.1), anchor="east")
    body += _lb(C, "C", shift=(-0.6, 0.3), anchor="east")
    body += _lb(M, "M", shift=(0.1, -0.55))
    body += _lb(D, "D", shift=(0.45, -0.4))
    body += _lb((0.45, 2.1), p.get("gap", "?"), anchor="west")
    return body


@figure("sim-pair-sides", "Два треугольника: подписанные стороны и отметки углов", "8")
def f_sim_pair_sides(p):
    T = [(0.0, 0.0), (4.6, 0.0), (1.75, 3.4)]
    s = float(p.get("scale2", 1.5))
    off = float(p.get("offset", 8.3))
    T2 = [(off + x * s, y * s) for (x, y) in T]
    n1 = p.get("names1", ["A", "B", "C"])
    n2 = p.get("names2", ["A_1", "B_1", "C_1"])
    body = poly(T, close=True) + poly(T2, close=True)
    body += _vlabels(T, n1, [(-0.6, -0.35), (0.6, -0.35), (0.2, 0.6)])
    body += _vlabels(T2, n2, [(-0.65, -0.45), (0.65, -0.45), (0.2, 0.6)])
    s1 = p.get("sides1", [])
    s2 = p.get("sides2", [])
    for i in range(3):
        if i < len(s1) and s1[i]:
            body += _side_label(T[i], T[(i + 1) % 3], T[(i + 2) % 3], s1[i], gap=0.75)
        if i < len(s2) and s2[i]:
            body += _side_label(T2[i], T2[(i + 1) % 3], T2[(i + 2) % 3], s2[i], gap=0.75)
    for i in p.get("mark1", []):
        body += angle_mark(T[i], T[(i + 1) % 3], T[(i + 2) % 3], r=1.15, n=2)
    for i in p.get("mark2", []):
        body += angle_mark(T2[i], T2[(i + 1) % 3], T2[(i + 2) % 3], r=1.3, n=2)
    return body


@figure("sim-tri-sides", "Треугольник с подписанными сторонами", "8")
def f_sim_tri_sides(p):
    T = [(0.0, 0.0), (5.0, 0.0), (1.9, 3.5)]
    names = p.get("names", ["A", "B", "C"])
    sides = p.get("sides", [])
    body = poly(T, close=True)
    body += _vlabels(T, names, [(-0.6, -0.35), (0.6, -0.35), (0.2, 0.6)])
    for i in range(3):
        if i < len(sides) and sides[i]:
            body += _side_label(T[i], T[(i + 1) % 3], T[(i + 2) % 3], sides[i], gap=0.75)
    return body


def main():
    ap = argparse.ArgumentParser(description="Геометрические чертежи для листов")
    ap.add_argument("figure", nargs="?", help="имя фигуры")
    ap.add_argument("--params", default="{}", help="JSON с параметрами")
    ap.add_argument("--svg", help="куда сохранить SVG")
    ap.add_argument("--png", help="куда сохранить PNG")
    ap.add_argument("--dpi", type=int, default=600)
    ap.add_argument("--json", action="store_true", help="напечатать результат как JSON")
    ap.add_argument("--list", action="store_true", help="список фигур")
    ap.add_argument("--sheet", help="контрольный лист: 7, 8 или all")
    ap.add_argument("-o", "--out", default="figures-sheet.pdf")
    a = ap.parse_args()

    if a.figure == "fetch-tectonic":
        print(fetch_tectonic(a.out if a.out != "figures-sheet.pdf" else None))
        return
    if a.figure == "where":
        print("Tectonic:", find_tectonic() or "не найден")
        print("Шрифт:", main_font())
        print("SVG:", "dvisvgm" if shutil.which("dvisvgm") else ("pdftocairo" if shutil.which("pdftocairo") else "PyMuPDF (если установлен)"))
        return

    if a.list:
        for n, v in sorted(FIGURES.items(), key=lambda kv: (kv[1]["class"], kv[0])):
            print("%-24s %s кл.  %s" % (n, v["class"], v["about"]))
        return

    if a.sheet:
        klass = None if a.sheet == "all" else a.sheet
        print("Готово:", build_sheet(klass, a.out))
        return

    if not a.figure:
        ap.error("нужно имя фигуры (или --list, или --sheet)")

    params = json.loads(a.params)
    prefix = a.svg[:-4] if a.svg else (a.png[:-4] if a.png else None)
    res = render(a.figure, params, prefix, a.dpi if a.png or not a.svg else 0)
    if a.svg and res.get("svg") and res["svg"] != a.svg:
        shutil.move(res["svg"], a.svg)
        res["svg"] = a.svg
    if a.png and res.get("png") and res["png"] != a.png:
        shutil.move(res["png"], a.png)
        res["png"] = a.png
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("%s: %.1f x %.1f мм" % (a.figure, res["w_mm"] or 0, res["h_mm"] or 0))


if __name__ == "__main__":
    main()
