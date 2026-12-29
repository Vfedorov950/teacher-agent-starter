"""Общие функции скриптов. Только стандартная библиотека Python 3.9+."""
from __future__ import annotations

import ast
import csv
import json
import re
import sys
from fractions import Fraction
from pathlib import Path

import os

_HERE = Path(__file__).resolve().parent
SKILLS_DIR = _HERE.parent if (_HERE / "SKILL.md").is_file() else _HERE
BUNDLE_ROOT = SKILLS_DIR.parent


def project_root():
    installed = os.environ.get("TEACHER_AGENT_PROJECT")
    if installed:
        return Path(installed).expanduser().resolve()
    # Исходная папка набора; установщик помечает установленные навыки.
    skill_installed = (_HERE / ".teacher-agent-installed").is_file()
    if not skill_installed:
        return BUNDLE_ROOT
    cwd = Path.cwd().resolve()
    config = BUNDLE_ROOT
    if cwd == config or cwd == SKILLS_DIR or SKILLS_DIR in cwd.parents:
        raise SystemExit("Запустите скрипт из папки проекта учителя, а не из папки настроек Мультитула.")
    for folder in (cwd, *cwd.parents):
        if (folder / "agent" / "USER.md").is_file():
            return folder
        if folder == Path.home().resolve():
            break
    return cwd


ROOT = project_root()
STATUSES = {"пройдено", "текущая", "не пройдено", "пробел"}
KTP_FIELDS = ["id", "предмет", "класс", "раздел", "тема", "часы", "дата", "статус", "результат"]


def setup_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def norm(value):
    return " ".join(str(value if value is not None else "").lower().replace("ё", "е").split())


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_name(text):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(text))
    text = " ".join(text.split()).strip(" .")
    return text[:100] or "материал"


def resolve_local(path, base=None):
    p = Path(path).expanduser()
    if p.is_absolute():
        return p
    if base is not None and (Path(base) / p).exists():
        return (Path(base) / p).resolve()
    if (ROOT / p).exists():
        return (ROOT / p).resolve()
    # Учебные данные из установленных навыков, если их нет в проекте учителя.
    if len(p.parts) > 1 and p.parts[0] == "skills" and ".." not in p.parts:
        candidate = SKILLS_DIR.joinpath(*p.parts[1:])
        if candidate.exists():
            return candidate.resolve()
    return (ROOT / p).resolve()


def read_ktp(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    if not text.strip():
        raise ValueError(f"Пустой файл КТП: {path}")
    header = text.splitlines()[0]
    delimiter = ";" if header.count(";") >= header.count(",") else ","
    reader = csv.DictReader(text.splitlines(keepends=True), delimiter=delimiter)
    fields = reader.fieldnames or []
    missing = [x for x in KTP_FIELDS if x not in fields]
    if missing:
        raise ValueError("В КТП нет столбцов: " + ", ".join(missing))
    rows = []
    seen = set()
    for n, row in enumerate(reader, 2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        row = {k: (row.get(k) or "").strip() for k in KTP_FIELDS}
        for k in ("id", "предмет", "класс", "тема"):
            if not row[k]:
                raise ValueError(f"КТП, строка {n}: пустое поле «{k}»")
        if row["статус"] not in STATUSES:
            raise ValueError(f"КТП, строка {n}: неизвестный статус «{row['статус']}». Допустимо: " + ", ".join(sorted(STATUSES)))
        if row["id"] in seen:
            raise ValueError(f"КТП, строка {n}: повторяется id {row['id']}")
        seen.add(row["id"])
        try:
            hours = Fraction(row["часы"].replace(",", ".")) if row["часы"] else Fraction(0)
        except (ValueError, ZeroDivisionError):
            raise ValueError(f"КТП, строка {n}: часы должны быть числом")
        if hours < 0:
            raise ValueError(f"КТП, строка {n}: отрицательное число часов")
        rows.append(row)
    return rows


def write_ktp(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=KTP_FIELDS, delimiter=";", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def select_ktp(rows, subject, cls):
    return [r for r in rows if norm(r["предмет"]) == norm(subject) and norm(r["класс"]) == norm(cls)]


def allowed_topics(rows, subject, cls, current=()):
    selected = select_ktp(rows, subject, cls)
    if not selected:
        raise ValueError(f"В КТП нет записей для предмета «{subject}», класс «{cls}»")
    by_id = {r["id"]: r for r in selected}
    for c in current:
        if c not in by_id:
            raise ValueError(f"Текущей темы «{c}» нет в КТП этого класса и предмета")
        if by_id[c]["статус"] not in ("текущая", "пройдено"):
            raise ValueError(f"Тема «{c}» имеет статус «{by_id[c]['статус']}»; сначала учитель должен подтвердить её в КТП")
    return {r["id"] for r in selected if r["статус"] == "пройдено" or r["id"] in current}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return a / b
        if isinstance(node.op, ast.Pow):
            if b.denominator != 1 or abs(b) > 20:
                raise ValueError("Допустима только целая степень от -20 до 20")
            return a ** int(b)
    raise ValueError("В calc допустимы только числа, скобки и операции + - * / **")


def calculate(expr):
    expr = str(expr).strip()
    if len(expr) > 200:
        raise ValueError("Слишком длинное выражение calc")
    try:
        return _eval(ast.parse(expr, mode="eval"))
    except (SyntaxError, ZeroDivisionError) as e:
        raise ValueError(f"Не удалось вычислить «{expr}»: {e}")


def parse_number(value):
    s = str(value).strip().replace(",", ".").replace("−", "-").replace(" ", "")
    return Fraction(s)


def validate_task(t, n=1):
    errors = []
    if not isinstance(t, dict):
        return [f"Задание {n}: ожидается объект JSON"]
    for k in ("question", "answer"):
        v = t.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            errors.append(f"Задание {n}: нет поля {k}")
    topics = t.get("topics")
    if not isinstance(topics, list) or not topics or not all(isinstance(x, str) and x.strip() for x in topics):
        errors.append(f"Задание {n}: topics должен быть непустым списком id тем КТП")
    options = t.get("options")
    if options is not None:
        if not isinstance(options, list) or len(options) < 2:
            errors.append(f"Задание {n}: в options должно быть хотя бы два варианта")
        else:
            opts = [str(x) for x in options]
            if len(set(opts)) != len(opts):
                errors.append(f"Задание {n}: варианты ответа повторяются")
            if str(t.get("answer")) not in opts:
                errors.append(f"Задание {n}: правильного ответа нет среди options")
    if t.get("calc") is not None:
        try:
            actual = calculate(t["calc"])
            given = parse_number(t.get("answer"))
            if actual != given:
                errors.append(f"Задание {n}: записан ответ {t.get('answer')}, а вычисление даёт {actual}")
        except (ValueError, ZeroDivisionError) as e:
            errors.append(f"Задание {n}: ошибка проверки вычисления: {e}")
    space = t.get("space", 1)
    if not isinstance(space, int) or isinstance(space, bool) or not 0 <= space <= 15:
        errors.append(f"Задание {n}: space — целое число строк от 0 до 15")
    return errors


def check_topics(t, allowed, n=1):
    missing = [x for x in t.get("topics", []) if x not in allowed]
    if missing:
        return [f"Задание {n}: темы не отмечены как пройденные или отсутствуют: " + ", ".join(missing)]
    return []


def run(main):
    setup_console()
    try:
        main()
    except (ValueError, OSError, KeyError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(1)
