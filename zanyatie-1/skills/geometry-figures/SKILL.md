---
name: geometry-figures
description: Геометрические чертежи и графики функций в SVG/PNG для рабочих листов. TikZ через Tectonic и запасные чертежи без LaTeX.
---

# Геометрические чертежи

## Где запускать

`<SKILL_DIR>` — папка этого `SKILL.md`. Запускайте команды из корня проекта учителя, результаты сохраняйте в `output/Тех/`. В Windows вместо `python3` может понадобиться `py` или `python`. Учителя в терминал не отправляйте: всё делайте сами.

Есть два способа. Оба дают SVG, который вставляется в поле `image` рабочего листа. Ещё проще указать чертёж прямо в задании листа полем `figure` (см. `worksheet-maker`).

## 1. Библиотека TikZ (как у автора курса)

`render_figure.py` — библиотека чертежей учителя: треугольники с медианой, высотой, биссектрисой, окружность, параллельные и секущая, параллелограмм, трапеция, вписанный угол, подобные треугольники (`sim-*`) и другие.

```bash
python3 "<SKILL_DIR>/render_figure.py" --list
python3 "<SKILL_DIR>/render_figure.py" triangle-median --params "{\"vertex\": \"B\"}" --svg output/Тех/median.svg --png output/Тех/median.png
python3 "<SKILL_DIR>/render_figure.py" where
```

Вершины треугольников и четырёхугольников задаются в params.labels, например ["K", "L", "M"]. У circle-terms центр — center_label (по умолчанию O), хорда — chord_labels (A, B), диаметр — diameter_labels (M, N). Любую подпись можно заменить через rename, например {"rename": {"O": "S"}}. Запасной SVG использует те же параметры.

Для сборки нужен **Tectonic** — один исполняемый файл, права администратора не нужны. Если его нет:

```bash
python3 "<SKILL_DIR>/render_figure.py" fetch-tectonic
```

Он скачается в `Тех/tectonic` проекта (Windows, macOS или Linux). При **первой** сборке Tectonic скачивает нужные пакеты TeX из интернета в свой кэш; дальше работает без сети. Если интернета нет, используйте способ 2.

SVG из PDF делает `dvisvgm`, если он есть, иначе `pdftocairo`, иначе PyMuPDF. PNG делает PyMuPDF.

Если учитель прямо просит TikZ или свой код TikZ, сохраните его в `.tex` (класс `standalone`, пакет `tikz`) и соберите тем же Tectonic: `tectonic fig.tex`, затем переведите PDF в SVG, как выше.

## 2. Без LaTeX и без интернета

`geometry.py` рисует SVG сам.

```bash
python3 "<SKILL_DIR>/geometry.py" triangle --sides 3 4 5 --out output/Тех/triangle.svg
python3 "<SKILL_DIR>/geometry.py" triangle --sides 5 6 7 --median C --hide-sides --out output/Тех/median.svg
python3 "<SKILL_DIR>/geometry.py" rectangle --width 6 --height 3 --diagonal --out output/Тех/rectangle.svg
python3 "<SKILL_DIR>/geometry.py" circle --radius 4 --diameter --out output/Тех/circle.svg
python3 "<SKILL_DIR>/geometry.py" plot --a 0.5 --b 0 --c -2 --range 5 --grid --out output/Тех/plot.svg
python3 "<SKILL_DIR>/geometry.py" figure --spec "{\"kind\": \"triangle\", \"sides\": [5, 5, 6], \"ticks\": {\"AC\": 1, \"BC\": 1}, \"angles\": {\"A\": \"70°\"}}" --out output/Тех/isosceles.svg --png
```

Описания для `figure --spec` и для поля `figure` листа:
- `triangle`: `sides` [AB, BC, CA] или `vertices` {"A": [x, y], ...} в клетках; `median`, `altitude`, `bisector` — вершина; `midline` — сторона основания, например `"AB"`; `ticks` {"AC": 1} — отметки равных сторон; `right_angle` — вершина; `angles` {"A": "40°"}; `side_labels`; `hide_sides`.
- `right-triangle` — прямоугольный треугольник с прямым углом A.
- `circle`: `radius`, `chord`, `diameter`, `tangent`, `center`.
- `angle`: `degrees`, `label`, `ray2_degrees` — луч внутри угла (биссектриса).
- `parallel` — две параллельные прямые и секущая, `mark` {"3": "", "6": ""}.
- `parallelogram`, `trapezoid`: `diagonals`, `midline`, `height`.

Если в листе указана TikZ-фигура `name`, а Tectonic нет, лист всё равно соберётся: для основных фигур есть запасной SVG. Для `sim-*` запасного варианта нет.

## Проверка чертежа
- Откройте SVG или PNG и посмотрите: обозначения совпадают с условием, отметки равных сторон, прямого угла и подписи на месте, ничего не наезжает.
- Пропорции соответствуют данным. Чертёж не раскрывает ответ.
- Чертёж понятен при чёрно-белой печати.
- Фото ученической работы перед разбором обезличьте.
