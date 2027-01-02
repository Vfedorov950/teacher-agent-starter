#!/usr/bin/env python3
"""Рабочий лист A4 и отдельный ключ из JSON."""
import argparse
import json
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
import mathfmt
import cherry_html
import figures
import cherry_adapter
from common import (ROOT, allowed_topics, check_topics, read_json, read_ktp,
                    resolve_local, run, safe_name, validate_task, write_json)

E = lambda x: html.escape(str(x if x is not None else ""))


def multiline(x):
    """Текст с формулами: дроби чертой, степени, корни (через KaTeX)."""
    return mathfmt.rich(x)


def class_label(cls):
    c = str(cls).strip()
    if "класс" in c.lower():
        return c
    if re.fullmatch(r"\d+\s*[-–]?\s*[А-Яа-яA-Za-z]?", c):
        return c + " класс"
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(демо|demo)", c, flags=re.I)
    if m:
        return m.group(1) + " класс (" + m.group(2).lower() + ")"
    return c


def subject_line(spec):
    subj = str(spec["subject"]).strip()
    subj = subj[:1].upper() + subj[1:]
    line = subj + ", " + class_label(spec["class"])
    if spec.get("variant"):
        line += " · Вариант " + str(spec["variant"])
    return line


def grid_svg():
    """Клетка 5 мм явными линиями от левого поля до правого и от верхнего до нижнего.
    Крайние линии сдвинуты внутрь на полтолщины, чтобы их не срезало."""
    w, h, step, sw = 184.0, 272.0, 5.0, 0.18
    lines = []
    x = 0.0
    while x <= w + 0.01:
        xx = min(max(x, sw / 2), w - sw / 2)
        lines.append(f'<line x1="{xx:.2f}" y1="0" x2="{xx:.2f}" y2="{h:.1f}"/>')
        x += step
    if (w - sw / 2) - xx > 0.5:
        lines.append(f'<line x1="{w - sw / 2:.2f}" y1="0" x2="{w - sw / 2:.2f}" y2="{h:.1f}"/>')
    y = 0.0
    while y <= h + 0.01:
        yy = min(max(y, sw / 2), h - sw / 2)
        lines.append(f'<line x1="0" y1="{yy:.2f}" x2="{w:.1f}" y2="{yy:.2f}"/>')
        y += step
    if (h - sw / 2) - yy > 0.5:
        lines.append(f'<line x1="0" y1="{h - sw / 2:.2f}" x2="{w:.1f}" y2="{h - sw / 2:.2f}"/>')
    return (f'<svg class="gridbg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
            f'<g stroke="#c9d3dc" stroke-width="{sw}">' + "".join(lines) + "</g></svg>")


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


MATH_SUBJECTS = ("матем", "алгебр", "геометр", "вероятн")


def is_math(spec):
    subj = str(spec.get("subject", "")).lower()
    return any(w in subj for w in MATH_SUBJECTS)


def figure_file(fig, base):
    """Поле figure: чертёж. TikZ-фигура из библиотеки учителя, если есть Tectonic;
    иначе (или для kind) — чистый SVG из geometry.py без LaTeX и интернета."""
    skill = _SKILL_DIR.parent / "geometry-figures"
    if not (skill / "geometry.py").is_file():
        skill = Path.home() / ".config" / "gigatool" / "skills" / "geometry-figures"
    if str(skill) not in sys.path:
        sys.path.insert(0, str(skill))
    if not isinstance(fig, dict) or not (fig.get("kind") or fig.get("name")):
        raise ValueError("figure: нужен объект с полем kind (например {\"kind\": \"triangle\", \"sides\": [5, 6, 7]}) "
                         "или name — имя TikZ-фигуры (например {\"name\": \"triangle-median\"})")
    folder = Path(base) / "_figures"
    folder.mkdir(parents=True, exist_ok=True)
    import hashlib
    key = json.dumps(fig, ensure_ascii=False, sort_keys=True)
    stem = folder / ("fig-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10])
    if fig.get("name") and not fig.get("fallback_only"):
        try:
            import render_figure
            if render_figure.find_tectonic():
                res = render_figure.render(fig["name"], fig.get("params") or {}, str(stem), 0)
                if res.get("svg") and Path(res["svg"]).is_file():
                    return Path(res["svg"])
                if res.get("png") and Path(res["png"]).is_file():
                    return Path(res["png"])
            else:
                print("Tectonic не найден: чертёж собран запасным способом (SVG). "
                      "Для TikZ агент может скачать Tectonic: render_figure.py fetch-tectonic.", file=sys.stderr)
        except Exception as e:  # noqa: BLE001 — лист должен собраться и без TikZ
            print(f"TikZ-чертёж не собрался ({e}); используется запасной SVG.", file=sys.stderr)
        fig = dict(fig.get("fallback") or tikz_fallback(fig))
    try:
        import geometry
    except ImportError:
        raise ValueError("Не найден навык geometry-figures: уберите поле figure или укажите готовый SVG в image")
    return geometry.draw_spec(fig, stem.with_suffix(".svg"))


TIKZ_TO_SVG = {
    "triangle": {"kind": "triangle"},
    "triangle-median": {"kind": "triangle", "median": "C"},
    "triangle-altitude": {"kind": "triangle", "altitude": "C"},
    "triangle-bisector": {"kind": "triangle", "bisector": "C"},
    "triangle-isosceles": {"kind": "triangle", "sides": [5, 5, 6], "ticks": {"AC": 1, "BC": 1}},
    "right-triangle": {"kind": "right-triangle"},
    "circle-terms": {"kind": "circle", "chord": [200, 250]},
    "parallel-secant": {"kind": "parallel"},
    "parallelogram": {"kind": "parallelogram", "diagonals": True},
    "trapezoid": {"kind": "trapezoid", "midline": True, "height": True},
    "midline": {"kind": "triangle", "midline": "AB"},
}


def tikz_fallback(fig):
    name = fig.get("name")
    if name not in TIKZ_TO_SVG:
        raise ValueError(f"Для TikZ-фигуры «{name}» нужен Tectonic, запасного SVG нет. "
                         "Агент может скачать Tectonic: python render_figure.py fetch-tectonic")
    fb = dict(TIKZ_TO_SVG[name])
    params = fig.get("params") or {}
    if params.get("vertex") and "median" in fb or params.get("vertex") and ("altitude" in fb or "bisector" in fb):
        for k in ("median", "altitude", "bisector"):
            if k in fb:
                fb[k] = params["vertex"]
    return fb


def image_html(task, base, field="image"):
    if field == "image" and not task.get("image") and task.get("figure"):
        p = figure_file(task["figure"], base)
    elif not task.get(field):
        return ""
    else:
        p = resolve_local(task[field], base)
    if not p.is_file():
        raise ValueError(f"Изображение не найдено: {task.get(field) or task.get('figure')}")
    types = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
    mime = types.get(p.suffix.lower())
    if not mime:
        raise ValueError(f"Неподдерживаемый формат изображения: {p.suffix}")
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    alt = task.get("image_alt", "Чертёж к заданию" if task.get("figure") and not task.get("image") else "Иллюстрация к заданию")
    caption = task.get("caption", "")
    if task.get("figure") and not task.get("image") and not caption:
        caption = ""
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
    sections_mode = isinstance(spec.get("sections"), list)
    need = ("subject", "class") if sections_mode else ("title", "subject", "class", "tasks")
    for k in need:
        if not spec.get(k) and not (k == "title" and sections_mode):
            raise ValueError(f"В описании листа нет поля {k}")
    if sections_mode and "title" not in spec:
        spec["title"] = "Рабочий лист"
    if not sections_mode and not isinstance(spec["tasks"], list):
        raise ValueError("tasks должен быть списком")
    if sections_mode and not spec.get("ktp"):
        return
    if spec.get("layout", "plain") not in ("plain", "grid", "lines"):
        raise ValueError("layout: допустимо plain, grid или lines")
    ktp = Path(ktp_override).resolve() if ktp_override else resolve_local(spec["ktp"])
    rows = read_ktp(ktp)
    current = spec.get("current", [])
    if not isinstance(current, list):
        raise ValueError("current должен быть списком id тем")
    allowed = allowed_topics(rows, spec["subject"], spec["class"], current)
    errors = []
    for i, t in enumerate(spec.get("tasks") or [], 1):
        e = validate_task(t, i)
        errors += e
        if not any("topics" in x for x in e) and isinstance(t, dict):
            errors += check_topics(t, allowed, i)
    if errors:
        raise ValueError("\n".join(errors))


def document(spec, key, base):
    primary = spec.get("large_print", False)
    layout = spec.get("layout") or ("grid" if is_math(spec) else "plain")
    answer_css = {
        "plain": "border-bottom: 0.3mm solid #999; height: 8mm;",
        "lines": "border-bottom: 0.3mm solid #888; height: 8mm;",
        "grid": "height: 15mm;",
    }[layout]
    if key:
        answer_css = "display: none;"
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
            elif t.get("key_figure"):
                b.append(image_html({"figure": t["key_figure"]}, base))
        b.append("</section>")
        parts.append("".join(b))

    title = E(spec["title"])
    heading = "Ключ для учителя. " + title if key else title
    student = "" if key else ("<div class='student'><span>Имя: <i class='w-name'></i></span>"
                              "<span>Класс: <i class='w-class'></i></span><span>Дата: <i class='w-date'></i></span></div>")
    intro = "" if key or not spec.get("instruction") else f"<p>{multiline(spec['instruction'])}</p>"
    footer = "Для учителя — ученикам не выдавать" if key else E(subject_line(spec))
    grid = grid_svg() if layout == "grid" and not key else ""
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading} ({E(spec['class'])})</title>
<style>
/*FONTS*/
@page {{ size: A4; margin: 12mm 13mm 13mm; }}
* {{ box-sizing: border-box; }}
html {{ background: #eee; }}
body {{ margin: 0 auto; background: white; width: 210mm; min-height: 297mm; padding: 12mm 13mm 13mm;
font-family: "PT Sans", "Segoe UI", "Noto Sans", Arial, "Liberation Sans", sans-serif;
font-size: {'16pt' if primary else '12pt'}; line-height: 1.35; color: #111;
-webkit-print-color-adjust: exact; print-color-adjust: exact; position: relative; }}
.gridbg {{ position: fixed; top: 0; left: 0; width: 184mm; height: 272mm; z-index: 0; }}
body > *:not(.gridbg) {{ position: relative; z-index: 1; }}
h1 {{ font-size: 1.45em; margin: 0 0 1.5mm; line-height: 1.2; }}
.meta {{ color: #333; margin-bottom: 2mm; }}
.student {{ display: flex; align-items: flex-end; gap: 8mm; margin: 2mm 0 4mm; padding-bottom: 1.5mm; border-bottom: 0.5mm solid #8d8d8d; }}
.student span {{ display: inline-flex; align-items: flex-end; white-space: nowrap; }}
.student i {{ display: inline-block; border-bottom: 0.3mm solid #444; height: 4.5mm; margin-left: 1.5mm; }}
.w-name {{ width: 70mm; }} .w-class {{ width: 18mm; }} .w-date {{ width: 28mm; }}
section {{ margin: 0 0 4mm; break-inside: avoid; }}
.q {{ line-height: 2.05; }}
section {{ margin-bottom: 3mm; }}
.answer-line {{ {answer_css} }}
.blank {{ display: inline-block; width: 7mm; border-bottom: 0.3mm solid #333; margin: 0 0.6mm; }}
.katex {{ font-size: 1.12em; }}
.katex .mfrac .fontsize-ensurer.reset-size6.size3 {{ font-size: 6em !important; }}
.kx-display {{ display: block; text-align: center; margin: 1mm 0; }}
figure {{ margin: 2mm 0; text-align: center; }}
figure img {{ background: transparent; }}
img {{ max-width: 100%; max-height: 105mm; object-fit: contain; }}
figcaption {{ font-size: 8.5pt; color: #333; }}
table {{ width: 100%; border-collapse: collapse; margin: 2mm 0; background: white; }}
th, td {{ border: 0.3mm solid #444; padding: 1.5mm 2mm; text-align: left; vertical-align: top; }}
.opts {{ list-style: none; padding: 0; margin: 1mm 0 2mm 5mm; }}
.hint {{ font-style: italic; margin-top: 1mm; color: #444; }}
blockquote {{ margin: 2mm 0 2mm 4mm; padding-left: 3mm; border-left: 0.5mm solid #777; }}
.demo {{ font-size: .7em; font-weight: normal; }}
footer {{ border-top: .2mm solid #aaa; padding-top: 2mm; font-size: 9pt; margin-top: 4mm; }}
@media print {{ html {{ background: white; }} body {{ width: auto; min-height: 0; padding: 0; }}
 }}
@media screen and (max-width: 800px) {{ body {{ width: 100%; }} }}
</style></head><body>
{grid}<h1>{heading}{demo}</h1>
<div class="meta">{E(subject_line(spec))}</div>
{student}{intro}
{''.join(parts)}
<footer>{footer}</footer>
<!--SCRIPTS-->
</body></html>
"""



def cherry_documents(spec, base, check_labels=True):
    """Лист и ключ движком Cherry Studio (HTML/CSS, шрифт Tinos)."""
    import tempfile
    cs = cherry_adapter.to_cherry(spec, base, resolve_local, subject_line, is_math)
    tmp = Path(tempfile.mkdtemp(prefix="sheet-"))
    cherry_html.build_html(cs, str(tmp / "sheet.html"))
    if check_labels:
        figures.check_figure_labels(cs, (tmp / "sheet.html").read_text(encoding="utf-8"))
    cherry_html.build_key_html(cs, str(tmp / "key.html"))
    return (tmp / "sheet.html").read_text(encoding="utf-8"), (tmp / "key.html").read_text(encoding="utf-8")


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
    cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run",
           "--no-pdf-header-footer", "--print-to-pdf-no-header",
           "--virtual-time-budget=15000",
           f"--print-to-pdf={target}",
           source.resolve().as_uri()]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        cmd.insert(1, "--no-sandbox")
    # Некоторые сборки Chrome записывают PDF, но не завершаются сами.
    # Ждём готовый файл и закрываем браузер, если он завис.
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        print("Браузер не смог создать PDF автоматически.", file=sys.stderr)
        return False
    import time
    deadline = time.time() + 90
    last_size, stable = -1, 0
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        size = target.stat().st_size if target.exists() else -1
        if size > 0 and size == last_size:
            stable += 1
            if stable >= 4:
                break
        else:
            stable = 0
        last_size = size
        time.sleep(0.5)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    if not target.exists() or target.stat().st_size == 0:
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
    sheet, key = cherry_documents(spec, path.parent, check_labels=a.check)
    if a.check:
        n = len(spec["tasks"]) if spec.get("tasks") else sum(len(x.get("items", []) or x.get("figures", []) or []) for x in spec.get("sections", []))
        print(f"Проверка пройдена: заданий {n}. Содержание и открытые ответы проверьте отдельно.")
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
    for t in spec.get("tasks") or []:
        t = dict(t)
        for field in ("image", "key_image"):
            if t.get(field):
                resolved = resolve_local(t[field], path.parent)
                try:
                    t[field] = resolved.relative_to(ROOT).as_posix()
                except ValueError:
                    t[field] = str(resolved)
        saved_tasks.append(t)
    if "tasks" in spec:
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
