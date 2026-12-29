#!/usr/bin/env python3
"""Банк заданий для любого предмета: поиск, добавление, заготовка листа."""
import argparse
import sys
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import (ROOT, allowed_topics, check_topics, norm, read_json, read_ktp,
                    run, validate_task, write_json)

DEFAULT = Path(__file__).resolve().parent / "demo-tasks.json"


def load(path):
    data = read_json(path)
    if not isinstance(data, list):
        raise ValueError("Банк должен быть списком JSON")
    errors, seen = [], set()
    for i, t in enumerate(data, 1):
        errors += validate_task(t, i)
        if isinstance(t, dict):
            for k in ("id", "subject", "source"):
                if not t.get(k):
                    errors.append(f"Задание {i}: нет поля {k}")
            tid = t.get("id")
            if tid in seen:
                errors.append(f"Задание {i}: повторяется id {tid}")
            seen.add(tid)
    if errors:
        raise ValueError("\n".join(errors))
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bank", default=str(DEFAULT), help="файл банка; указывать до команды")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="проверить банк")
    add = sub.add_parser("add", help="добавить задания из JSON-файла")
    add.add_argument("file")
    find = sub.add_parser("find", help="найти задания только по пройденным темам")
    find.add_argument("--ktp", required=True)
    find.add_argument("--subject", required=True)
    find.add_argument("--class", dest="cls", required=True)
    find.add_argument("--topic", action="append", default=[], help="id темы; можно повторять")
    find.add_argument("--query", default="", help="слово или часть слова")
    find.add_argument("--level", choices=["базовый", "средний", "повышенный"])
    find.add_argument("--limit", type=int, default=5)
    find.add_argument("--current", action="append", default=[], help="тема текущего урока по указанию учителя")
    find.add_argument("--out", help="сохранить заготовку рабочего листа JSON")
    find.add_argument("--title", default="", help="название рабочего листа")
    a = p.parse_args()

    bank_path = Path(a.bank)
    if a.cmd == "add" and not bank_path.exists():
        bank = []
    else:
        bank = load(bank_path)

    if a.cmd == "check":
        print(f"Банк в порядке: {len(bank)} заданий.")
        return
    if a.cmd == "add":
        if bank_path.resolve() == DEFAULT.resolve() and (DEFAULT.parent / ".teacher-agent-installed").is_file():
            raise ValueError("Учебный банк не изменяется. Создайте свой: --bank agent/task-bank.json add ...")
        new = read_json(a.file)
        if isinstance(new, dict):
            new = [new]
        if not isinstance(new, list):
            raise ValueError("Добавляемый файл должен содержать задание или список заданий")
        errors = []
        seen = {t["id"] for t in bank}
        for i, t in enumerate(new, 1):
            errors += validate_task(t, i)
            if isinstance(t, dict):
                for k in ("id", "subject", "source"):
                    if not t.get(k):
                        errors.append(f"Задание {i}: нет поля {k}")
                if t.get("id") in seen:
                    errors.append(f"Задание {i}: id {t.get('id')} уже есть или повторяется")
                seen.add(t.get("id"))
        if errors:
            raise ValueError("\n".join(errors))
        write_json(bank_path, bank + new)
        print(f"Добавлено: {len(new)}. Файл: {bank_path.resolve()}")
        return

    if a.limit < 1:
        raise ValueError("--limit должен быть больше нуля")
    rows = read_ktp(a.ktp)
    allowed = allowed_topics(rows, a.subject, a.cls, a.current)
    for topic in a.topic:
        if topic not in allowed:
            raise ValueError(f"Тема «{topic}» не отмечена как пройденная в этом классе")
    found = []
    for t in bank:
        if norm(t["subject"]) != norm(a.subject) or check_topics(t, allowed):
            continue
        if t.get("class") and norm(t["class"]) != norm(a.cls):
            continue
        if a.topic and not set(a.topic).intersection(t["topics"]):
            continue
        if a.level and t.get("level") != a.level:
            continue
        hay = norm(" ".join([str(t["question"]), str(t["answer"]), " ".join(t.get("tags", []))]))
        if a.query and norm(a.query) not in hay:
            continue
        found.append(t)
    found = found[:a.limit]
    for t in found:
        print(f"{t['id']} | {t.get('level', '')} | {t['question']}")
    if not found:
        print("Подходящих заданий нет.")
    if a.out:
        if not found:
            raise ValueError("Заготовка не создана: нет подходящих заданий")
        out = Path(a.out)
        if out.exists():
            raise ValueError(f"Файл уже существует: {out}")
        ktp = Path(a.ktp).resolve()
        try:
            ktp_value = str(ktp.relative_to(ROOT))
        except ValueError:
            ktp_value = str(ktp)
        spec = {
            "title": a.title or "Проверочные вопросы",
            "subject": a.subject,
            "class": a.cls,
            "ktp": ktp_value,
            "layout": "grid" if norm(a.subject) == "математика" else "plain",
            "tasks": found,
        }
        if a.current:
            spec["current"] = a.current
        write_json(out, spec)
        print(f"Заготовка: {out.resolve()}")


if __name__ == "__main__":
    run(main)
