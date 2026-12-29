#!/usr/bin/env python3
"""Поиск свободных изображений на Wikimedia Commons с сохранением лицензии."""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import read_json, run, write_json

API = "https://commons.wikimedia.org/w/api.php"
UA = "TeacherAgentStarter/1.0 (educational worksheet tool)"
MIMES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


class Strip(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(value):
    p = Strip()
    p.feed(str(value or ""))
    return " ".join("".join(p.parts).split())


def get(url, limit=15_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(limit + 1)
        ctype = r.headers.get_content_type()
    if len(data) > limit:
        raise ValueError("Слишком большой ответ сервера")
    return data, ctype


def free_license(name):
    n = name.strip().lower()
    if not n or re.search(r"\b(nc|nd)\b", n):
        return False
    return (n in ("public domain", "pd", "cc0", "cc0 1.0") or n.startswith("pd-")
            or n.startswith("pd ") or bool(re.match(r"^cc by(?:-sa)? \d", n)))


def search(query, limit):
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": query, "gsrnamespace": 6, "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|mime|extmetadata",
        "iiurlwidth": 1000, "iiextmetadatalanguage": "ru",
    }
    data, _ = get(API + "?" + urllib.parse.urlencode(params))
    pages = json.loads(data.decode("utf-8")).get("query", {}).get("pages", {})
    result = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 0)):
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        val = lambda k: plain((meta.get(k) or {}).get("value", ""))
        lic = val("LicenseShortName")
        result.append({
            "title": p.get("title", ""),
            "author": val("Artist"),
            "license": lic,
            "license_url": val("LicenseUrl"),
            "restrictions": val("Restrictions"),
            "source": info.get("descriptionurl", ""),
            "download": info.get("thumburl") or info.get("url", ""),
            "free": free_license(lic),
        })
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="найти изображения")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=8)
    s.add_argument("--out", default="output/Тех/tmp/commons.json")
    d = sub.add_parser("download", help="скачать выбранное свободное изображение")
    d.add_argument("results")
    d.add_argument("--number", type=int, required=True, help="номер в сохранённом списке, с 1")
    d.add_argument("--out", required=True, help="путь без расширения")
    a = p.parse_args()
    try:
        if a.cmd == "search":
            if not 1 <= a.limit <= 20:
                raise ValueError("--limit: от 1 до 20")
            found = [x for x in search(a.query, a.limit) if x["free"]]
            write_json(a.out, found)
            for i, x in enumerate(found, 1):
                print(f"{i}. {x['title']} | {x['author'] or 'автор не указан'} | {x['license']}\n   {x['source']}")
            print(f"Сохранено результатов: {len(found)} → {Path(a.out).resolve()}")
            return

        found = read_json(a.results)
        if not 1 <= a.number <= len(found):
            raise ValueError("Нет такого номера")
        x = found[a.number - 1]
        if not free_license(x.get("license", "")):
            raise ValueError("Лицензия не входит в список разрешённых для автоматического скачивания")
        url = x["download"]
        u = urllib.parse.urlparse(url)
        if u.scheme != "https" or u.hostname not in ("upload.wikimedia.org", "thumb.wikimedia.org"):
            raise ValueError("Ожидалась ссылка на файл Wikimedia")
        data, ctype = get(url)
        if ctype not in MIMES:
            raise ValueError(f"Неподдерживаемый тип изображения: {ctype}")
        target = Path(a.out + MIMES[ctype])
        meta = Path(str(target) + ".json")
        if target.exists() or meta.exists():
            raise ValueError(f"Файл уже существует: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        record = dict(x, downloaded=date.today().isoformat())
        write_json(meta, record)
        print(target.resolve())
        print(f"Подпись: {x['author'] or 'автор не указан'}. {x['license']}. {x['source']}")
    except urllib.error.URLError as e:
        raise ValueError(f"Wikimedia Commons недоступна: {e}. Нарисуйте собственную схему или попробуйте другой источник.")


if __name__ == "__main__":
    run(main)
