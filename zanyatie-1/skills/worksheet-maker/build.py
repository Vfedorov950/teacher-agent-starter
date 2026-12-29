#!/usr/bin/env python3
"""Рабочий лист A4 и отдельный ключ из JSON."""
import argparse
import base64
import html
import re
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

_SKILL_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
# Установленный навык содержит common.py; в исходной папке он общий.
sys.path.insert(0, str(_SKILL_DIR if (_SKILL_DIR / "common.py").is_file() else _SKILL_DIR.parent))
from common import (ROOT, allowed_topics, check_topics, read_json, read_ktp,
                    resolve_local, run, safe_name, validate_task, write_json)

E = lambda x: html.escape(str(x if x is not None else ""))


def multiline(x):
    return E(x).replace("\n", "<br>")


def svg_caption(p):
    """Подпись из метаданных автора и лицензии внутри SVG."""
    if p.suffix.lower() != ".svg":
        return ""
    try:
        text = p.read_bytes().decode("utf-8-sig")
        # Внешние определения сущностей для подписи не нужны.
        text = re.sub(r"<!DOCTYPE\s+svg\b[^\[>]*>", "", text, flags=re.I)
        if re.search(r"<!DOCTYPE|<!ENTITY", text, flags=re.I):
            return ""
        root = ET.fromstring(text)
    except (UnicodeDecodeError, ET.ParseError):
        return ""

    def local(tag):
        return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""

    author, license_name = "", ""
    for md in root:
        if local(md.tag) != "metadata":
            continue
        for el in md.iter():
            name = local(el.tag)
            value = " ".join("".join(el.itertext()).split())
            if name == "creator" and value and not author:
                author = value
            elif name in ("rights", "license") and value and not license_name:
                license_name = value
    if author and license_name:
        return f"Схема: {author}, {license_name}"
    if author:
        return f"Схема: {author}"
    if license_name:
        return f"Схема: {license_name}"
    return ""


def image_html(task, base):
    if not task.get("image"):
        return ""
    p = resolve_local(task["image"], base)
    if not p.is_file():
        raise ValueError(f"Изображение не найдено: {task['image']}")
    types = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
    mime = types.get(p.suffix.lower())
    if not mime:
        raise ValueError(f"Неподдерживаемый формат изображения: {p.suffix}")
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    alt = task.get("image_alt", "Иллюстрация к заданию")
    caption = task.get("caption", "")
    embedded = svg_caption(p)
    if embedded:
        current = str(caption or "").strip()
        unknown = re.search(
            r"(?:автор|лицензи|источник)[^.\n]{0,80}(?:не\s*(?:указан|извест)|неизвест)"
            r"|(?:автор|лицензи)\w*(?:\s+и\s+\w+)?\s+не\s*определ",
            current, flags=re.I)
        if not current or unknown:
            caption = embedded
        elif embedded.casefold() not in current.casefold():
            credit = embedded.removeprefix("Схема: ") if hasattr(embedded, "removeprefix") else embedded[len("Схема: "):]
            parts = [part.strip() for part in credit.split(", ")]
            if not all(part.casefold() in current.casefold() for part in parts):
                caption = current + (" " if current.endswith((".", "!", "?")) else ". ") + embedded
    cap = f"<figcaption>{E(caption)}</figcaption>" if caption else ""
    return f'<figure><img src="data:{mime};base64,{data}" alt="{E(alt)}">{cap}</figure>'


def table_html(t):
    if not t:
        return ""
    if not isinstance(t, dict) or not isinstance(t.get("headers"), list) or not isinstance(t.get("rows"), list):
        raise ValueError("table должен содержать списки headers и rows")
    n = len(t["headers"])
    out = ["<table><thead><tr>" + "".join(f"<th>{multiline(h)}</th>" for h in t["headers"]) + "</tr></thead><tbody>"]
    for row in t["rows"]:
        if not isinstance(row, list) or len(row) != n:
            raise ValueError("В таблице число ячеек строки не совпадает с числом заголовков")
        out.append("<tr>" + "".join(f"<td>{multiline(c)}</td>" for c in row) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def validate(spec, ktp_override=None):
    if not isinstance(spec, dict):
        raise ValueError("Описание листа должно быть объектом JSON")
    for k in ("title", "subject", "class", "tasks", "ktp"):
        if not spec.get(k):
            raise ValueError(f"В описании листа нет поля {k}")
    if not isinstance(spec["tasks"], list):
        raise ValueError("tasks должен быть списком")
    if spec.get("layout", "plain") not in ("plain", "grid", "lines"):
        raise ValueError("layout: допустимо plain, grid или lines")
    ktp = Path(ktp_override).resolve() if ktp_override else resolve_local(spec["ktp"])
    rows = read_ktp(ktp)
    current = spec.get("current", [])
    if not isinstance(current, list):
        raise ValueError("current должен быть списком id тем")
    allowed = allowed_topics(rows, spec["subject"], spec["class"], current)
    errors = []
    for i, t in enumerate(spec["tasks"], 1):
        e = validate_task(t, i)
        errors += e
        if not any("topics" in x for x in e) and isinstance(t, dict):
            errors += check_topics(t, allowed, i)
    if errors:
        raise ValueError("\n".join(errors))


def document(spec, key, base):
    primary = spec.get("large_print", False)
    layout = spec.get("layout", "plain")
    answer_css = {
        "plain": "border-bottom: 0.3mm solid #999; height: 8mm;",
        "lines": "border-bottom: 0.3mm solid #888; height: 8mm;",
        "grid": "height: 5mm; background-image: linear-gradient(to right, #bbb 0.15mm, transparent 0.15mm), linear-gradient(to bottom, #bbb 0.15mm, transparent 0.15mm); background-size: 5mm 5mm;",
    }[layout]
    variant = f" · Вариант {E(spec['variant'])}" if spec.get("variant") else ""
    demo = " <span class='demo'>(учебный пример)</span>" if spec.get("demo") else ""
    parts = []
    for i, t in enumerate(spec["tasks"], 1):
        b = [f"<section><div class='q'><b>{i}.</b> {multiline(t['question'])}</div>"]
        if t.get("text"):
            b.append(f"<blockquote>{multiline(t['text'])}</blockquote>")
        if not key:
            b.append(table_html(t.get("table")))
            b.append(image_html(t, base))
            if t.get("options"):
                letters = "АБВГДЕЖЗИК"
                if spec["subject"].lower() == "английский язык":
                    letters = "ABCDEFGHIJ"
                opts = []
                for j, o in enumerate(t["options"]):
                    letter = letters[j] if j < len(letters) else str(j + 1)
                    opts.append(f"<li><span>{letter})</span> {multiline(o)}</li>")
                b.append("<ul class='opts'>" + "".join(opts) + "</ul>")
            if t.get("hint"):
                b.append(f"<div class='hint'>Подсказка: {multiline(t['hint'])}</div>")
            b.extend(["<div class='answer-line'></div>"] * t.get("space", 1))
        else:
            b = [f"<section><div class='q'><b>{i}.</b> {multiline(t['answer'])}</div>"]
            if t.get("explanation"):
                b.append(f"<div>Пояснение: {multiline(t['explanation'])}</div>")
            if t.get("criteria"):
                b.append(f"<div>Критерии: {multiline(t['criteria'])}</div>")
            if t.get("key_image"):
                b.append(image_html({"image": t["key_image"], "image_alt": t.get("image_alt", "Ответ"), "caption": t.get("caption", "")}, base))
        b.append("</section>")
        parts.append("".join(b))

    title = E(spec["title"])
    heading = "Ключ для учителя. " + title if key else title
    student = "" if key else "<div class='student'>Имя: ______________________________ &nbsp;&nbsp; Дата: ____________</div>"
    intro = "" if key or not spec.get("instruction") else f"<p>{multiline(spec['instruction'])}</p>"
    footer = "Для учителя — ученикам не выдавать" if key else E(spec["subject"]) + " · " + E(spec["class"])
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading} ({E(spec['class'])})</title>
<style>
@page {{ size: A4; margin: 14mm 13mm 15mm; }}
* {{ box-sizing: border-box; }}
html {{ background: #eee; }}
body {{ margin: 0 auto; background: white; width: 210mm; padding: 14mm 13mm;
font-family: "Times New Roman", "Liberation Serif", "DejaVu Serif", serif;
font-size: {'16pt' if primary else '12pt'}; line-height: 1.3; color: #111; }}
h1 {{ font-size: 1.5em; margin: 0 0 3mm; }}
.meta {{ color: #333; margin-bottom: 3mm; }}
.student {{ margin: 4mm 0; }}
section {{ margin: 0 0 5mm; break-inside: avoid; }}
.answer-line {{ {answer_css} }}
figure {{ margin: 3mm 0; text-align: center; }}
img {{ max-width: 100%; max-height: 105mm; object-fit: contain; }}
figcaption {{ font-size: 8.5pt; color: #333; }}
table {{ width: 100%; border-collapse: collapse; margin: 2mm 0; }}
th, td {{ border: 0.3mm solid #444; padding: 1.5mm 2mm; text-align: left; vertical-align: top; }}
.opts {{ list-style: none; padding: 0; margin: 1mm 0 2mm 5mm; }}
.hint {{ font-style: italic; margin-top: 1mm; }}
blockquote {{ margin: 2mm 0 2mm 4mm; padding-left: 3mm; border-left: 0.5mm solid #777; }}
.demo {{ font-size: .7em; font-weight: normal; }}
footer {{ border-top: .2mm solid #aaa; padding-top: 2mm; font-size: 9pt; }}
@media print {{ html {{ background: white; }} body {{ width: auto; padding: 0; }} }}
@media screen and (max-width: 800px) {{ body {{ width: 100%; }} }}
</style></head><body>
<h1>{heading}{demo}</h1>
<div class="meta">{E(spec['subject'])} · {E(spec['class'])}{variant}</div>
{student}{intro}
{''.join(parts)}
<footer>{footer}</footer>
</body></html>
"""


def browser():
    custom = os.environ.get("BROWSER_BIN")
    if custom and Path(custom).is_file():
        return custom
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge", "msedge", "yandex-browser"):
        p = shutil.which(name)
        if p:
            return p
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            candidates += [
                str(Path(base) / "Google/Chrome/Application/chrome.exe"),
                str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
            ]
    return next((p for p in candidates if Path(p).is_file()), None)


def to_pdf(exe, source, target):
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as profile:
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run",
               "--no-pdf-header-footer", "--print-to-pdf-no-header",
               f"--user-data-dir={profile}", f"--print-to-pdf={target}",
               source.resolve().as_uri()]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.insert(1, "--no-sandbox")
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            print("Браузер не смог создать PDF автоматически.", file=sys.stderr)
            return False
    if r.returncode != 0 or not target.exists() or target.stat().st_size == 0:
        print("PDF не создан: браузер завершился с ошибкой.", file=sys.stderr)
        return False
    return True


def weasy_pdf(source, target):
    """Запасной способ, если у пользователя установлен WeasyPrint."""
    code = ("import sys; from weasyprint import HTML; "
            "HTML(filename=sys.argv[1]).write_pdf(sys.argv[2])")
    try:
        r = subprocess.run([sys.executable, "-c", code, str(source), str(target)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and target.exists() and target.stat().st_size > 0


def has_weasy():
    import importlib.util
    return importlib.util.find_spec("weasyprint") is not None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", help="описание листа JSON")
    p.add_argument("--ktp", help="другой файл КТП вместо указанного в описании")
    p.add_argument("--out", default=str(ROOT / "output"), help="папка результатов")
    p.add_argument("--pdf", action="store_true", help="дополнительно создать PDF установленным браузером")
    p.add_argument("--check", action="store_true", help="только проверить описание")
    p.add_argument("--force", action="store_true", help="перезаписать существующие файлы")
    a = p.parse_args()
    path = Path(a.spec).resolve()
    spec = read_json(path)
    validate(spec, a.ktp)
    sheet = document(spec, False, path.parent)
    key = document(spec, True, path.parent)
    if a.check:
        print(f"Проверка пройдена: заданий {len(spec['tasks'])}. Содержание и открытые ответы проверьте отдельно.")
        return

    out = Path(a.out).resolve()
    folder = out / safe_name(spec["class"]) / safe_name(spec["subject"])
    name = f"{safe_name(spec['title'])} ({safe_name(spec['class'])})"
    if spec.get("variant"):
        name += f" Вариант {safe_name(spec['variant'])}"
    files = [folder / f"{name}.html", folder / f"{name}. ключ.html"]
    spec_out = out / "Тех" / "specs" / safe_name(spec["subject"]) / f"{name}.json"
    pdfs = [f.with_suffix(".pdf") for f in files]
    existing = [f for f in files + pdfs + [spec_out] if f.exists()]
    if existing and not a.force:
        raise ValueError("Файлы уже существуют; выберите другое название или --force: " + str(existing[0]))

    # Сохраняем абсолютные пути изображений нельзя переносить. Приводим их к путям от корня,
    # если изображение найдено относительно исходного описания.
    saved = dict(spec)
    saved_tasks = []
    for t in spec["tasks"]:
        t = dict(t)
        for field in ("image", "key_image"):
            if t.get(field):
                resolved = resolve_local(t[field], path.parent)
                try:
                    t[field] = resolved.relative_to(ROOT).as_posix()
                except ValueError:
                    t[field] = str(resolved)
        saved_tasks.append(t)
    saved["tasks"] = saved_tasks
    if a.ktp:
        resolved = Path(a.ktp).resolve()
        try:
            saved["ktp"] = resolved.relative_to(ROOT).as_posix()
        except ValueError:
            saved["ktp"] = str(resolved)

    folder.mkdir(parents=True, exist_ok=True)
    files[0].write_text(sheet, encoding="utf-8")
    files[1].write_text(key, encoding="utf-8")
    if spec_out.resolve() != path:
        write_json(spec_out, saved)
    for f in files + [spec_out]:
        print(f)

    if a.pdf:
        exe = browser()
        weasy = has_weasy()
        ok = True
        for src, dst in zip(files, pdfs):
            if dst.exists():
                dst.unlink()
            done = to_pdf(exe, src, dst) if exe else False
            if not done:
                # Второй файл не ждёт повторно, если браузер не работает.
                exe = None
                if weasy:
                    if dst.exists():
                        dst.unlink()
                    done = weasy_pdf(src, dst)
            if done:
                print(dst)
            else:
                ok = False
        if not ok:
            print("Откройте HTML в браузере и выберите «Печать» → «Сохранить как PDF», формат A4.")
    elif a.force:
        stale = [f for f in pdfs if f.exists()]
        for f in stale:
            f.unlink()
            print(f"Удалён устаревший PDF: {f}")


if __name__ == "__main__":
    run(main)
