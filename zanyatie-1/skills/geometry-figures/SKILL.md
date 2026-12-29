---
name: geometry-figures
description: Геометрические чертежи и графики функций в SVG для печати.
---

# Геометрические чертежи

## Где запускать

`<SKILL_DIR>` — полный путь к папке, в которой лежит этот `SKILL.md`. Подставьте его перед запуском команд. Файлы навыка расположены рядом с `SKILL.md` или во вложенных папках.

- macOS, Linux: `$HOME/.config/gigatool/skills/geometry-figures`
- Windows, PowerShell: `$env:USERPROFILE\.config\gigatool\skills\geometry-figures`
- Windows, командная строка: `%USERPROFILE%\.config\gigatool\skills\geometry-figures`
- Без установки, из папки `zanyatie-1`: `skills/geometry-figures`

Запускайте команды из корня открытого проекта (папки учителя). Пути `agent/`, `output/`, `knowledge/`, `examples/` и `subjects/` считаются от корня проекта. Результаты сохраняйте только в проект. В Windows вместо `python3` может понадобиться `py` или `python`. Пути с пробелами берите в двойные кавычки.


```bash
python3 "<SKILL_DIR>/geometry.py" triangle --sides 3 4 5 --out output/Тех/tmp/triangle.svg
python3 "<SKILL_DIR>/geometry.py" triangle --sides 5 6 7 --median C --hide-sides --out output/Тех/tmp/median.svg
python3 "<SKILL_DIR>/geometry.py" rectangle --width 6 --height 3 --diagonal --out output/Тех/tmp/rectangle.svg
python3 "<SKILL_DIR>/geometry.py" circle --radius 4 --out output/Тех/tmp/circle.svg
python3 "<SKILL_DIR>/geometry.py" plot --a 0.5 --b 0 --c -2 --range 5 --grid --out output/Тех/tmp/plot.svg
```

- `triangle --sides AB BC CA`: треугольник ABC. `--median A|B|C` проводит медиану, `--hide-sides` скрывает длины сторон.
- `rectangle`: прямоугольник ABCD; `--diagonal` добавляет диагональ.
- `circle`: окружность с радиусом; `--diameter` показывает диаметр и его длину.
- `plot`: график y = ax² + bx + c. По умолчанию a = 0, b = 1, c = 0, то есть y = x.
- `--grid` добавляет вспомогательную сетку. На чертеже сетка не гарантирует точный размер 5 мм при печати.

Вставьте готовый SVG в поле `image` рабочего листа.

## Проверка чертежа
- Обозначения совпадают с условием.
- Пропорции соответствуют заданным величинам.
- Подписи не пересекаются с линиями.
- Чертёж не раскрывает ответ, который ученик должен найти.
- На рисунке нет лишних элементов. Если нужна другая фигура, агент может создать отдельный SVG или расширить скрипт с согласия учителя.

При разборе фотографии чертежа сначала отделите данные условия от предположений по виду рисунка. Фото ученической работы предварительно обезличьте.
