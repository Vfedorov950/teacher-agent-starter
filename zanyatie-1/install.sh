#!/bin/sh
# Установка навыков и агентов в Мультитул для текущего пользователя.
set -eu

die() { printf 'Ошибка: %s\n' "$*" >&2; exit 1; }

case "$#" in
  0) ;;
  1) case "$1" in
       -h|--help) printf 'Использование: sh install.sh\nУстанавливает навыки и агентов в ~/.config/gigatool.\n'; exit 0 ;;
       *) die "Неизвестный параметр: $1" ;;
     esac ;;
  *) die "Использование: sh install.sh" ;;
esac

[ -n "${HOME:-}" ] || die "Не задана домашняя папка HOME."
case "$HOME" in /*) ;; *) die "HOME должен быть полным путём." ;; esac

SRC=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
DEST="$HOME/.config/gigatool"

[ -f "$SRC/skills/common.py" ] || die "Не найден skills/common.py. Запустите установщик из распакованного набора."
[ -d "$SRC/gigatool/agent" ] || die "Не найдена папка gigatool/agent."

mkdir -p "$DEST/skills" "$DEST/agent"
DEST_REAL=$(CDPATH= cd -- "$DEST" && pwd -P)
[ "$SRC" != "$DEST_REAL" ] || die "Папка набора совпадает с папкой установки."
for parent in "$DEST/skills" "$DEST/agent"; do
  real=$(CDPATH= cd -- "$parent" && pwd -P)
  case "$real/" in
    "$SRC/skills/"*|"$SRC/gigatool/"*) die "Папка установки пересекается с исходной: $real" ;;
  esac
done

STAGE=$(mktemp -d "$DEST/.teacher-agent-stage.XXXXXX")
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_BASE="$HOME/.config/gigatool-backups"
BACKUP=""
COMPLETE=0
: > "$STAGE/done"

rollback() {
  code=$?
  trap - EXIT HUP INT TERM
  if [ "$COMPLETE" -ne 1 ]; then
    tab=$(printf '\t')
    while IFS="$tab" read -r kind name; do
      [ -n "$kind" ] || continue
      rel="$kind/$name"
      rm -rf -- "${DEST:?}/$rel"
      if [ -n "$BACKUP" ]; then
        if [ -e "$BACKUP/$rel" ] || [ -L "$BACKUP/$rel" ]; then
          mv -- "$BACKUP/$rel" "$DEST/$rel" || printf 'Не удалось восстановить %s\n' "$rel" >&2
        fi
      fi
    done < "$STAGE/done"
    printf 'Установка не завершена. Предыдущие файлы восстановлены, если они были.\n' >&2
  fi
  rm -rf -- "$STAGE"
  exit "$code"
}
trap rollback EXIT
trap 'exit 1' HUP INT TERM

valid_name() {
  case "$1" in
    ''|*[!abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-]*) die "Недопустимое имя: $1" ;;
  esac
}

mkdir -p "$STAGE/skills" "$STAGE/agent"
count_skills=0
count_agents=0

for dir in "$SRC"/skills/*/; do
  [ -f "$dir/SKILL.md" ] || continue
  name=$(basename "$dir")
  valid_name "$name"
  cp -R "$SRC/skills/$name" "$STAGE/skills/$name"
  find "$STAGE/skills/$name" -type d -name __pycache__ -prune -exec rm -rf {} +
  find "$STAGE/skills/$name" -type f \( -name '*.pyc' -o -name .DS_Store \) -exec rm -f {} +
  cp "$SRC/skills/common.py" "$STAGE/skills/$name/common.py"
  printf 'teacher-agent-starter\n' > "$STAGE/skills/$name/.teacher-agent-installed"
  count_skills=$((count_skills + 1))
done

for file in "$SRC"/gigatool/agent/*.md; do
  [ -f "$file" ] || continue
  name=$(basename "$file")
  valid_name "$name"
  cp "$file" "$STAGE/agent/$name"
  count_agents=$((count_agents + 1))
done

[ "$count_skills" -gt 0 ] && [ "$count_agents" -gt 0 ] || die "В наборе нет навыков или агентов."

install_one() {
  kind=$1
  name=$2
  target="$DEST/$kind/$name"
  if [ -e "$target" ] || [ -L "$target" ]; then
    if [ -z "$BACKUP" ]; then
      mkdir -p "$BACKUP_BASE"
      BACKUP=$(mktemp -d "$BACKUP_BASE/$STAMP.XXXXXX")
    fi
    mkdir -p "$BACKUP/$kind"
    mv -- "$target" "$BACKUP/$kind/$name"
  fi
  printf '%s\t%s\n' "$kind" "$name" >> "$STAGE/done"
  mv -- "$STAGE/$kind/$name" "$target"
}

for dir in "$STAGE"/skills/*; do
  install_one skills "$(basename "$dir")"
done
for file in "$STAGE"/agent/*; do
  install_one agent "$(basename "$file")"
done

COMPLETE=1
printf 'Готово. Установлено навыков: %s, агентов: %s.\nПапка: %s\n' "$count_skills" "$count_agents" "$DEST"
if [ -n "$BACKUP" ]; then
  printf 'Резервная копия прежних файлов: %s\n' "$BACKUP"
fi
printf 'opencode.json не изменён. Перезапустите Мультитул и откройте через Ctrl+O папку занятия: учебный агент включится автоматически.\n'
