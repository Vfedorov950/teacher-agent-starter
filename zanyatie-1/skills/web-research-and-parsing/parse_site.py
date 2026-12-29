#!/usr/bin/env python3
"""Сохраняет текст открытой веб-страницы и список ссылок; скачивает выбранные документы."""
import argparse
import hashlib
import io
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zipfile
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import norm, run, write_json

UA = "TeacherAgentStarter/1.0 (educational use)"
MAX = 20_000_000
DOC = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".rtf", ".txt", ".csv")


class Page(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.parts = []
        self.links = []
        self.skip = 0
        self.in_title = False
        self.title_parts = []
        self.link = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript", "svg", "template"):
            self.skip += 1
        if self.skip:
            return
        if tag == "title":
            self.in_title = True
        if tag in ("p","div","br","li","tr","section","article","h1","h2","h3","h4","table","ul","ol"):
            self.parts.append("\n")
        if tag in ("h1","h2","h3","h4"):
            self.parts.append("#" * int(tag[1]) + " ")
        if tag == "a" and attrs.get("href"):
            href = urllib.parse.urljoin(self.url, attrs["href"].strip())
            self.link = {"url": urllib.parse.urldefrag(href)[0], "text": ""}
        if tag in ("td","th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script","style","noscript","svg","template"):
            self.skip = max(0, self.skip-1)
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title = False
        if tag == "a" and self.link is not None:
            self.link["text"] = " ".join(self.link["text"].split())
            if urllib.parse.urlparse(self.link["url"]).scheme in ("http","https"):
                self.links.append(self.link)
            self.link = None
        if tag in ("p","div","li","tr","h1","h2","h3","h4"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        self.parts.append(data)
        if self.link is not None:
            self.link["text"] += data

    def result(self):
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        text = "\n".join(line for line in lines if line and not re.fullmatch(r"#+", line))
        unique, seen = [], set()
        for l in self.links:
            if l["url"] not in seen:
                seen.add(l["url"])
                unique.append(l)
        return " ".join("".join(self.title_parts).split()), text, unique


def check_url(url):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http","https") or not p.hostname:
        raise ValueError(f"Нужен адрес http или https: {url}")
    if p.username or p.password:
        raise ValueError("Адрес с логином или паролем не поддерживается")
    return p


robots_cache = {}


def allowed(url):
    p = check_url(url)
    origin = f"{p.scheme}://{p.netloc}"
    if origin not in robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        robots = origin + "/robots.txt"
        try:
            req = urllib.request.Request(robots, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                rp.parse(r.read(1_000_000).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                rp.parse([])
            elif e.code in (401, 403):
                rp.parse(["User-agent: *", "Disallow: /"])
            else:
                raise ValueError(f"Не удалось проверить robots.txt ({e.code}): {robots}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ValueError(f"Не удалось проверить robots.txt: {robots}: {e}")
        robots_cache[origin] = rp
    return robots_cache[origin].can_fetch(UA, url)


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        if not allowed(newurl):
            raise ValueError(f"Перенаправление запрещено robots.txt: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, respect=True):
    check_url(url)
    if respect and not allowed(url):
        raise ValueError(f"robots.txt запрещает автоматическую загрузку: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    opener = urllib.request.build_opener(Redirect())
    try:
        with opener.open(req, timeout=30) as r:
            data = r.read(MAX+1)
            if len(data) > MAX:
                raise ValueError("Файл больше 20 МБ")
            return data, r.headers, r.geturl()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ValueError(f"Не удалось загрузить {url}: {e}")


def decode(data, headers):
    charset = headers.get_content_charset() if headers else None
    if not charset:
        m = re.search(br'charset\s*=\s*["\']?([a-zA-Z0-9_-]+)', data[:3000], re.I)
        if m:
            charset = m.group(1).decode("ascii")
    for enc in (charset, "utf-8", "cp1251"):
        if enc:
            try:
                return data.decode(enc)
            except (LookupError, UnicodeDecodeError):
                pass
    return data.decode("utf-8", "replace")


def docx_text(data):
    import xml.etree.ElementTree as ET
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > MAX:
            raise ValueError("Слишком большой DOCX")
        root = ET.fromstring(z.read(info))
    return "\n".join("".join(t.text or "" for t in p.iter(ns+"t")) for p in root.iter(ns+"p"))


def extract(path):
    p = Path(path)
    data = p.read_bytes()
    ext = p.suffix.lower()
    if ext == ".docx":
        return docx_text(data)
    if ext in (".html", ".htm"):
        parser = Page(p.resolve().as_uri())
        parser.feed(decode(data, None))
        return parser.result()[1]
    if ext in (".txt", ".md", ".csv"):
        return decode(data, None)
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                import fitz
            except ImportError:
                raise ValueError("Для чтения PDF установите с согласия учителя pypdf или откройте PDF встроенным инструментом агента")
            with fitz.open(p) as doc:
                text = "\n".join(page.get_text() for page in doc)
        else:
            text = "\n".join(page.extract_text() or "" for page in PdfReader(str(p)).pages)
        if not text.strip():
            raise ValueError("В PDF нет текстового слоя: вероятно, это скан. Нужен OCR.")
        return text
    raise ValueError(f"Формат {ext} этим скриптом не поддерживается")


def is_doc(url):
    return urllib.parse.urlparse(url).path.lower().endswith(DOC)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("page", help="сохранить страницу и ссылки")
    src = g.add_mutually_exclusive_group(required=True)
    src.add_argument("--url")
    src.add_argument("--file", help="сохранённая HTML-страница")
    g.add_argument("--base-url", default="", help="адрес сохранённой страницы для относительных ссылок")
    g.add_argument("--out", default="output/Тех/web")
    g.add_argument("--filter", default="", help="слова через запятую для отбора ссылок")
    g.add_argument("--docs-only", action="store_true", help="оставить только ссылки на документы")
    d = sub.add_parser("download", help="скачать выбранный документ")
    d.add_argument("url")
    d.add_argument("--out", default="knowledge/web")
    e = sub.add_parser("extract", help="извлечь текст из локального HTML, DOCX, PDF или TXT")
    e.add_argument("file")
    e.add_argument("--out")
    s = sub.add_parser("github", help="найти открытые проекты на GitHub")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)
    a = p.parse_args()

    if a.cmd == "page":
        if a.url:
            data, headers, final = fetch(a.url)
            if headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
                raise ValueError("Это не HTML-страница. Для документа используйте download.")
            content = decode(data, headers)
        else:
            content = decode(Path(a.file).read_bytes(), None)
            final = a.base_url
        parser = Page(final)
        parser.feed(content)
        title, text, links = parser.result()
        words = [norm(w) for w in a.filter.split(",") if w.strip()]
        if words:
            links = [l for l in links if any(w in norm(l["text"] + " " + urllib.parse.unquote(l["url"])) for w in words)]
        if a.docs_only:
            links = [l for l in links if is_doc(l["url"])]
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out/"page.md").write_text(f"# {title or 'Веб-страница'}\n\nИсточник: {final or a.file}\nДата: {date.today().isoformat()}\n\n{text}\n",encoding="utf-8")
        write_json(out/"links.json", links)
        print(f"Страница: {(out/'page.md').resolve()}")
        print(f"Ссылки: {(out/'links.json').resolve()} ({len(links)})")
        for i,l in enumerate(links[:30],1):
            print(f"{i}. {l['text'] or '(без текста)'} — {l['url']}")
        if len(links)>30:
            print("Остальные ссылки — в links.json.")
        return

    if a.cmd == "download":
        data, headers, final = fetch(a.url)
        name = Path(urllib.parse.unquote(urllib.parse.urlparse(final).path)).name or "document"
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:150]
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        target = out/name
        if target.exists():
            target = out/(hashlib.sha256(data).hexdigest()[:8] + "-" + name)
            if target.exists():
                raise ValueError(f"Файл уже существует: {target}")
        target.write_bytes(data)
        write_json(Path(str(target)+".source.json"), {
            "source": final, "date": date.today().isoformat(),
            "type": headers.get_content_type(), "sha256": hashlib.sha256(data).hexdigest()
        })
        print(target.resolve())
        return

    if a.cmd == "extract":
        text = extract(a.file)
        if a.out:
            out = Path(a.out)
            if out.exists():
                raise ValueError(f"Файл уже существует: {out}")
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(text,encoding="utf-8")
            print(out.resolve())
        else:
            print(text)
        return

    if a.cmd == "github":
        import json
        if not 1 <= a.limit <= 10:
            raise ValueError("--limit: от 1 до 10")
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({"q":a.query,"per_page":a.limit})
        req = urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req,timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError,TimeoutError,OSError) as e:
            raise ValueError(f"Поиск GitHub не выполнен: {e}. Попробуйте поиск через браузер.")
        for item in data.get("items",[]):
            lic = (item.get("license") or {}).get("spdx_id") or "лицензия не указана"
            archived = " | АРХИВНЫЙ" if item.get("archived") else ""
            print(f"{item['full_name']} | ★ {item.get('stargazers_count',0)} | {lic} | обновлён {str(item.get('pushed_at',''))[:10]}{archived}")
            print(f"  {item.get('description') or ''}\n  {item['html_url']}")
        if not data.get("items"):
            print("Ничего не найдено.")


if __name__ == "__main__":
    run(main)
