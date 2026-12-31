#!/usr/bin/env python3
"""Формулы для рабочего листа: запись учителя -> TeX -> KaTeX (офлайн).

Понимает два способа записи:
- TeX между долларами: $\\frac{1}{3}+\\frac{1}{6}$, $$...$$ (отдельной строкой);
- простую запись из навыка учителя: 3/5, 2 1/3, ?/8, a/7, x^2, x^10, a^{m+n},
  a_1, √(x+1), √2, \\frac{14^2}{21^2}.

KaTeX лежит в assets/katex и встраивается в HTML, поэтому лист печатается
без интернета. Если есть Node.js, формулы собираются заранее (тогда PDF
сделает и WeasyPrint). Иначе их собирает сам Chrome/Edge при печати.
"""
import base64
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
KATEX = HERE / "assets" / "katex"
FONTS = HERE / "assets" / "fonts"

# Дробь простой записью: 3/5, a/7, ?/8. Не трогаем даты 01.09/2026 и «км/ч» с точкой.
FRAC_RE = re.compile(r"(?<![\w.,/»])([\dA-Za-zА-Яа-я?□]+)/([\dA-Za-zА-Яа-я?□]+)(?![\w/])")
MIXED_RE = re.compile(r"(?<![\w/])(\d+) (\d+)/(\d+)(?![\w/])")
UNITS = {"км", "м", "см", "дм", "мм", "ч", "мин", "с", "кг", "г", "л", "шт", "руб", "га", "т", "мл"}

_DOLLAR = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$", re.S)


def _atom_after_power(s):
    return s


def plain_to_tex(s):
    """Простая запись -> TeX. Возвращает (tex, есть_ли_формула)."""
    found = False
    frags = []

    def keep(tex):
        frags.append(tex)
        return "\x00%d\x00" % (len(frags) - 1)

    # \frac{...}{...}, записанный без долларов
    def frac_cmd(m):
        nonlocal found
        found = True
        return keep(r"\dfrac{%s}{%s}" % (m.group(1), m.group(2)))
    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", frac_cmd, s)

    def mixed(m):
        nonlocal found
        found = True
        return keep(r"%s\dfrac{%s}{%s}" % (m.group(1), m.group(2), m.group(3)))
    s = MIXED_RE.sub(mixed, s)

    def frac(m):
        nonlocal found
        a, b = m.group(1), m.group(2)
        if a.lower() in UNITS and b.lower() in UNITS:
            return m.group(0)  # км/ч — это единицы, а не дробь
        found = True
        wrap = lambda x: r"\text{%s}" % x if re.search(r"[А-Яа-я]", x) else x
        return keep(r"\dfrac{%s}{%s}" % (wrap(a), wrap(b)))
    s = FRAC_RE.sub(frac, s)

    # степени: x^10 целиком, а не «x¹0»
    def power_braced(m):
        nonlocal found
        found = True
        return "^{%s}" % m.group(1)
    s2 = re.sub(r"\^\{([^{}]+)\}", power_braced, s)
    s2 = re.sub(r"\^(-?\d+)", lambda m: "^{%s}" % m.group(1), s2)
    s2 = re.sub(r"\^(-?[A-Za-z])", lambda m: "^{%s}" % m.group(1), s2)
    if s2 != s:
        found = True
    s = s2
    s3 = re.sub(r"_\{([^{}]+)\}", lambda m: "_{%s}" % m.group(1), s)
    s3 = re.sub(r"_(\d+)", lambda m: "_{%s}" % m.group(1), s3)
    if s3 != s:
        found = True
    s = s3

    def root_p(m):
        nonlocal found
        found = True
        return r"\sqrt{%s}" % m.group(1)
    s = re.sub(r"\u221a\(([^()]*)\)", root_p, s)
    s = re.sub(r"\u221a ?(\d+(?:[,.]\d+)?|[A-Za-z\u0410-\u044f])", root_p, s)

    if not found:
        return s, False

    # Кириллица вне формул внутри одного фрагмента: если во фрагменте есть
    # формула, русский текст вокруг неё заворачиваем в \text{}, иначе KaTeX
    # напечатает его курсивом как переменные.
    parts = re.split(r"(\x00\d+\x00|\^\{[^{}]*\}|_\{[^{}]*\}|\\sqrt\{[^{}]*\})", s)
    out = []
    for p in parts:
        if not p:
            continue
        if p.startswith("\x00") or p.startswith("^") or p.startswith("_") or p.startswith("\\sqrt"):
            out.append(p)
            continue
        # слова из двух и более кириллических букв, числа рядом оставляем
        p = re.sub(r"[А-Яа-яЁё][А-Яа-яЁё\s]*[А-Яа-яЁё]|[А-Яа-яЁё]",
                   lambda m: m.group(0) if len(m.group(0)) == 1 and m.group(0) not in "иИвВсСкКуУоОаА" else r"\text{%s}" % m.group(0), p)
        # пробелы вне \text схлопываются, поэтому сохраняем их
        out.append(p)
    s = "".join(out)
    # одиночные русские предлоги/союзы тоже текстом
    s = s.replace(" ", r"\ ")
    s = re.sub(r"\\text\{([^{}]*)\}", lambda m: r"\text{%s}" % m.group(1).replace(r"\ ", " "), s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: frags[int(m.group(1))], s)
    s = s.replace("<b>", r"\mathbf{").replace("</b>", "}")
    return s, True


def _escape_text(s):
    return html.escape(s, quote=False)


def display_fractions(tex):
    """Дроби в листах — в полный размер (\dfrac), чтобы их легко читали в 5–6 классе."""
    return re.sub(r"\\[dt]?frac\b", lambda _: "\\dfrac", tex)


def rich(value):
    """Текст задания -> HTML с формулами. Перевод строки -> <br>."""
    s = "" if value is None else str(value)
    lines = s.split("\n")
    return "<br>".join(_rich_line(x) for x in lines)


def _span(tex, display=False):
    cls = "kx kx-display" if display else "kx"
    return '<span class="%s">%s</span>' % (cls, html.escape(display_fractions(tex.strip()), quote=False))


def _rich_line(s):
    out = []
    pos = 0
    for m in _DOLLAR.finditer(s):
        out.append(_plain(s[pos:m.start()]))
        if m.group(1) is not None:
            out.append(_span(m.group(1), True))
        else:
            out.append(_span(m.group(2)))
        pos = m.end()
    out.append(_plain(s[pos:]))
    return "".join(out)


def _plain(s):
    if not s:
        return ""
    # <b> и <i> из простой записи сохраняем как разметку
    tex, has = plain_to_tex(s)
    if has:
        # пробел перед $...$ остаётся в конце как «\ » — убираем, иначе ошибка KaTeX
        tex = tex.rstrip()
        while tex.endswith("\\"):
            tex = tex[:-1].rstrip()
        lead = " " if s[:1].isspace() else ""
        tail = " " if s[-1:].isspace() else ""
        return lead + _span(tex) + tail
    parts = re.split(r"(</?[bi]>)", s)
    res = []
    for p in parts:
        if p in ("<b>", "</b>", "<i>", "</i>"):
            res.append(p)
        else:
            t = _escape_text(p)
            # « … » между пробелами — место вписать знак
            t = re.sub(r"(?<=\s)\u2026(?=\s)", '<span class="blank"></span>', t)
            res.append(t)
    return "".join(res)


def has_math(doc):
    return 'class="kx' in doc


# ---------------------------------------------------------------- ресурсы

def _data_uri(path, mime):
    return "data:%s;base64,%s" % (mime, base64.b64encode(path.read_bytes()).decode("ascii"))


def font_css():
    faces = [("PTSans-Regular.woff2", 400, "normal"), ("PTSans-Bold.woff2", 700, "normal"),
             ("PTSans-Italic.woff2", 400, "italic"), ("PTSans-BoldItalic.woff2", 700, "italic")]
    out = []
    for name, weight, style in faces:
        p = FONTS / name
        if p.is_file():
            out.append('@font-face{font-family:"PT Sans";font-weight:%d;font-style:%s;'
                       'src:url(%s) format("woff2");}' % (weight, style, _data_uri(p, "font/woff2")))
    return "".join(out)


def katex_css():
    css = (KATEX / "katex.min.css").read_text(encoding="utf-8")

    def repl(m):
        p = KATEX / m.group(1)
        return "url(%s)" % _data_uri(p, "font/woff2") if p.is_file() else m.group(0)
    return re.sub(r"url\((fonts/[^)]+\.woff2)\)", repl, css)


RENDER_JS = """
(function(){
  function go(){
    var els = document.querySelectorAll('.kx');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      try {
        katex.render(el.textContent, el, {throwOnError: false, displayMode: el.classList.contains('kx-display'), output: 'html', strict: 'ignore'});
      } catch (e) { el.setAttribute('data-error', '1'); }
    }
    document.documentElement.setAttribute('data-math', 'done');
  }
  if (document.fonts && document.fonts.ready) { document.fonts.ready.then(go, go); } else { go(); }
})();
"""


def katex_scripts():
    js = (KATEX / "katex.min.js").read_text(encoding="utf-8")
    end = "</" + "script>"
    return "<script>" + js + end + "<script>" + RENDER_JS + end


def node_bin():
    custom = os.environ.get("NODE_BIN")
    if custom and Path(custom).is_file():
        return custom
    return shutil.which("node")


def prerender(doc):
    """Собрать формулы через Node.js заранее. Возвращает (html, получилось)."""
    node = node_bin()
    if not node or not has_math(doc):
        return doc, False
    items = []
    for m in re.finditer(r'<span class="(kx[^"]*)">(.*?)</span>', doc, re.S):
        items.append({"cls": m.group(1), "tex": html.unescape(m.group(2))})
    if not items:
        return doc, False
    script = (
        "const katex=require(process.argv[1]);let s='';process.stdin.setEncoding('utf8');"
        "process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>{"
        "const items=JSON.parse(s);const out=items.map(it=>{try{return katex.renderToString(it.tex,"
        "{throwOnError:false,displayMode:it.cls.indexOf('kx-display')>=0,output:'html',strict:'ignore'})}"
        "catch(e){return null}});process.stdout.write(JSON.stringify(out));});")
    try:
        r = subprocess.run([node, "-e", script, str(KATEX / "katex.min.js")],
                           input=json.dumps(items), capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        rendered = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        rendered = None
    if not rendered or len(rendered) != len(items):
        return doc, False
    it = iter(rendered)

    def repl(m):
        h = next(it)
        if h is None:
            return m.group(0)
        return '<span class="%s rendered">%s</span>' % (m.group(1), h)
    return re.sub(r'<span class="(kx[^"]*)">(.*?)</span>', repl, doc, flags=re.S), True


def finish(doc):
    """Вставить шрифты, KaTeX и, если можно, заранее собранные формулы."""
    doc, pre = prerender(doc)
    css = font_css()
    scripts = ""
    if has_math(doc):
        css += katex_css()
        if not pre:
            scripts = katex_scripts()
    doc = doc.replace("/*FONTS*/", css, 1).replace("<!--SCRIPTS-->", scripts, 1)
    return doc, pre
