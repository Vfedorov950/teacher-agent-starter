#!/usr/bin/env python3
"""КТП: посмотреть темы, проверить файл, отметить статус темы."""
import argparse
import sys
from fractions import Fraction
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import STATUSES, norm, read_ktp, run, write_ktp


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show", help="показать темы класса")
    s.add_argument("file")
    s.add_argument("--subject", required=True, help="предмет")
    s.add_argument("--class", dest="cls", required=True, help="класс")
    s.add_argument("--passed", action="store_true", help="только пройденные темы")
    v = sub.add_parser("check", help="проверить формат КТП")
    v.add_argument("file")
    m = sub.add_parser("mark", help="изменить статус по подтверждению учителя")
    m.add_argument("file")
    m.add_argument("--id", required=True, nargs="+")
    m.add_argument("--status", required=True, choices=sorted(STATUSES))
    m.add_argument("--confirmed", action="store_true", help="учитель подтвердил изменение")
    a = p.parse_args()
    rows = read_ktp(a.file)

    if a.cmd == "check":
        print(f"КТП в порядке: {len(rows)} тем.")
        return
    if a.cmd == "mark":
        if not a.confirmed:
            raise ValueError("Изменение выполняется только после подтверждения учителя: добавьте --confirmed")
        ids = {r["id"] for r in rows}
        unknown = set(a.id) - ids
        if unknown:
            raise ValueError("Неизвестные id: " + ", ".join(sorted(unknown)))
        for r in rows:
            if r["id"] in a.id:
                r["статус"] = a.status
        write_ktp(a.file, rows)
        print(f"Обновлено: {', '.join(a.id)} — {a.status}")
        return

    selected = [r for r in rows if norm(r["предмет"]) == norm(a.subject) and norm(r["класс"]) == norm(a.cls)]
    if not selected:
        raise ValueError(f"Нет записей: {a.subject}, {a.cls}")
    print(f"{a.subject}, {a.cls}")
    for r in selected:
        if a.passed and r["статус"] != "пройдено":
            continue
        date = f" | {r['дата']}" if r["дата"] else ""
        print(f"{r['id']} | {r['статус']} | {r['тема']}{date}")
    total = sum((Fraction(r["часы"].replace(",", ".")) for r in selected if r["часы"]), Fraction(0))
    print(f"Всего тем: {len(selected)}; часов: {float(total):g}")


if __name__ == "__main__":
    run(main)
