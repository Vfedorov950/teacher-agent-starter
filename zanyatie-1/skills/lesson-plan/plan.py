#!/usr/bin/env python3
"""Собирает план урока из JSON в Markdown и проверяет время и темы."""
import argparse
import sys
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import ROOT, allowed_topics, read_json, read_ktp, resolve_local, run, safe_name


def cell(x):
    return str(x if x is not None else "").replace("|", "\\|").replace("\n", "<br>")


def bullet(items):
    if isinstance(items, str):
        items = [items]
    return "\n".join(f"- {x}" for x in items) if items else "- Не указано."


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec")
    p.add_argument("--out", help="выходной Markdown")
    p.add_argument("--check", action="store_true")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    d = read_json(a.spec)
    for k in ("subject","class","topic","duration","goal","results","stages","ktp","topics"):
        if not d.get(k):
            raise ValueError(f"Нет поля {k}")
    rows = read_ktp(resolve_local(d["ktp"]))
    allowed = allowed_topics(rows,d["subject"],d["class"],d.get("current",[]))
    bad = [t for t in d["topics"] if t not in allowed]
    if bad:
        raise ValueError("Темы не разрешены КТП: " + ", ".join(bad))
    if not isinstance(d["duration"],(int,float)) or d["duration"] <= 0:
        raise ValueError("duration должно быть положительным числом минут")
    total = 0
    for i,s in enumerate(d["stages"],1):
        for k in ("name","minutes","teacher","students","check"):
            if s.get(k) in (None,""):
                raise ValueError(f"Этап {i}: нет поля {k}")
        if not isinstance(s["minutes"],(int,float)) or s["minutes"] <= 0:
            raise ValueError(f"Этап {i}: minutes должно быть положительным числом")
        total += s["minutes"]
    if abs(total-d["duration"]) > 1e-6:
        raise ValueError(f"Сумма этапов {total:g} мин., а длительность урока {d['duration']:g} мин.")
    res = d["results"]
    if not isinstance(res,dict) or not res.get("subject"):
        raise ValueError("results.subject: нужны предметные результаты")
    if a.check:
        print(f"План проверен: {len(d['stages'])} этапов, {total:g} мин.")
        return

    support = d.get("support",{})
    lines = [
        f"# План урока: {d['topic']}", "",
        f"**Предмет:** {d['subject']}  ",
        f"**Класс:** {d['class']}  ",
        f"**Длительность:** {d['duration']} мин.  ",
        f"**Тип урока:** {d.get('type','комбинированный')}", "",
    ]
    if d.get("demo"):
        lines += ["> Вымышленный учебный пример.", ""]
    lines += [
        "## Цель", "", str(d["goal"]), "",
        "## Планируемые результаты", "",
        "**Предметные**", "", bullet(res.get("subject",[])), "",
        "**Метапредметные (УУД)**", "", bullet(res.get("meta",[])), "",
        "**Личностные**", "", bullet(res.get("personal",[])), "",
        "## Оборудование и материалы", "", bullet(d.get("materials",[])), "",
        "## Ход урока", "",
        "| № | Этап | Мин. | Действия учителя | Действия учеников | Проверка результата |",
        "|---|---|---:|---|---|---|",
    ]
    for i,s in enumerate(d["stages"],1):
        lines.append("| " + " | ".join(cell(v) for v in (i,s["name"],s["minutes"],s["teacher"],s["students"],s["check"])) + " |")
    lines += [
        "", "## Поддержка и дифференциация", "",
        "**Кому нужна опора:** " + str(support.get("basic","Не указано.")), "",
        "**Кому нужно усложнение:** " + str(support.get("advanced","Не указано.")), "",
        "## Домашнее задание", "", str(d.get("homework","Без домашнего задания.")), "",
        "## Основание", "", bullet(d.get("sources",["С ФГОС и ФОП не сверено."])), "",
    ]
    if a.out:
        out = Path(a.out)
    else:
        out = ROOT/"output"/safe_name(d["class"])/safe_name(d["subject"])/f"{safe_name(d['topic'])} ({safe_name(d['class'])}). план.md"
    if out.exists() and not a.force:
        raise ValueError(f"Файл уже существует: {out}. Используйте --force для перезаписи.")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text("\n".join(lines),encoding="utf-8")
    print(out.resolve())


if __name__ == "__main__":
    run(main)
