"""Перевод описания листа курса (tasks) в формат движка Cherry Studio (sections).

Описание в формате движка (есть "sections") передаётся как есть.
"""
import base64
import copy
from pathlib import Path

LETTERS = "АБВГДЕЖЗИК"


def _item_from_task(t, base, resolve_local):
    it = {"text": t.get("question", "")}
    if t.get("text"):
        it["text"] += "<br/>" + str(t["text"])
    if t.get("options"):
        opts = []
        for j, o in enumerate(t["options"]):
            letter = LETTERS[j] if j < len(LETTERS) else str(j + 1)
            opts.append("%s) %s" % (letter, o))
        it["text"] += "<br/>" + "&nbsp;&nbsp;&nbsp;".join(opts)
    if t.get("hint"):
        h = str(t["hint"])
        it["hint"] = h if h.lower().startswith("подсказка") else "Подсказка: " + h
    fig = t.get("figure")
    if isinstance(fig, dict):
        if fig.get("name"):
            it["figure"] = fig["name"]
            it["params"] = fig.get("params") or {}
        elif fig.get("kind"):
            it["figure"] = fig["kind"]
            # Описание с kind задаёт чертёж в формате geometry.py.
            it["params"] = {"_svg_spec": copy.deepcopy(fig)}
    elif isinstance(fig, str):
        it["figure"] = fig
        it["params"] = t.get("params") or {}
    if t.get("image"):
        it["image"] = str(resolve_local(t["image"], base))
    if t.get("space") is not None:
        try:
            it["work_mm"] = max(6.0, float(t["space"]) * 10.0)
        except (TypeError, ValueError):
            pass
    return it


def to_cherry(spec, base, resolve_local, subject_line, is_math):
    if spec.get("sections") is not None:
        out = copy.deepcopy(spec)
        if not out.get("meta") and spec.get("subject") and spec.get("class"):
            out["meta"] = subject_line(spec)
        for sec in out.get("sections", []):
            for it in sec.get("items", []) or []:
                if isinstance(it, dict) and it.get("image"):
                    it["image"] = str(resolve_local(it["image"], base))
        if "answers" not in out and spec.get("tasks"):
            out["answers"] = _answers(spec["tasks"])
        return out

    tasks = spec.get("tasks", [])
    layout = spec.get("layout") or ("grid" if is_math(spec) else "plain")
    out = {
        "title": spec.get("title", ""),
        "meta": subject_line(spec),
        "grid": layout == "grid",
        "frames": spec.get("frames", "line"),
    }
    if spec.get("demo"):
        out["title"] = out["title"]  # пометка «учебный пример» не печатается отдельно
    if spec.get("instruction"):
        out["subtitle"] = spec["instruction"]
    for k in ("memo", "footer", "field_labels", "fields", "collar_mm", "css_extra"):
        if k in spec:
            out[k] = copy.deepcopy(spec[k])
    items = [_item_from_task(t, base, resolve_local) for t in tasks]
    has_pic = any(it.get("figure") or it.get("image") for it in items)
    if has_pic:
        sec = {"kind": "drawings", "cols": int(spec.get("cols", 1)), "items": items,
               "draw_h_mm": float(spec.get("draw_h_mm", 62 if not is_math(spec) else 36))}
    else:
        sec = {"kind": "tasks", "items": items, "work_mm": 14}
    if spec.get("section_title"):
        sec["title"] = spec["section_title"]
    out["sections"] = [sec]
    out["answers"] = _answers(tasks)
    return out


def _answers(tasks):
    ans = []
    for i, t in enumerate(tasks, 1):
        a = {"n": i, "answer": t.get("answer", "")}
        sol = []
        if t.get("explanation"):
            sol.append(str(t["explanation"]))
        if t.get("criteria"):
            sol.append("Критерии: " + str(t["criteria"]))
        if sol:
            a["solution"] = " ".join(sol)
        ans.append(a)
    return ans
