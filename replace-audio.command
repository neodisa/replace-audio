#!/usr/bin/env bash
# Drag-and-drop wrapper для align_audio.py
# Перетащи папку с видео и аудио (.wav или .mp3) на иконку этого файла в Finder.
# Скрипт лежит рядом — replace-audio.command + align_audio.py.

set -euo pipefail

# --- 1. Найти, где мы лежим ----------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$SCRIPT_DIR/align_audio.py"

if [[ ! -f "$PY" ]]; then
  echo "❌ Не нашёл align_audio.py рядом с $0" >&2
  read -n 1 -s -r -p "Нажми любую клавишу..."
  exit 1
fi

# --- 2. Проверить системные зависимости ---------------------------------------
missing=()
for tool in ffmpeg ffprobe rubberband python3; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    missing+=("$tool")
  fi
done

if (( ${#missing[@]} > 0 )); then
  echo "❌ Не хватает: ${missing[*]}"
  echo
  echo "Установи через Homebrew:"
  echo "  brew install ffmpeg rubberband python"
  read -n 1 -s -r -p "Нажми любую клавишу..."
  exit 1
fi

# --- 3. Поставить python-пакеты в локальный venv рядом со скриптом -----------
VENV="$SCRIPT_DIR/.venv"
if [[ ! -d "$VENV" ]]; then
  echo "⚙️  Создаю venv в $VENV…"
  python3 -m venv "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

# проверка пакетов: ставим только если чего-то нет
python -c "import numpy, scipy, soundfile" 2>/dev/null || {
  echo "⚙️  Ставлю numpy/scipy/soundfile в venv…"
  pip install --quiet --upgrade pip
  pip install --quiet numpy scipy soundfile
}

# --- 4. Аргумент — путь к папке ------------------------------------------------
if [[ $# -lt 1 ]]; then
  echo "Перетащи папку с видео и аудио (.wav или .mp3) на этот файл (или передай путь аргументом)."
  read -n 1 -s -r -p "Нажми любую клавишу..."
  exit 1
fi

FOLDER="$1"
if [[ ! -d "$FOLDER" ]]; then
  echo "❌ Это не папка: $FOLDER"
  read -n 1 -s -r -p "Нажми любую клавишу..."
  exit 1
fi

# --- 5. Запуск -----------------------------------------------------------------
echo "▶️  Папка: $FOLDER"
echo
python "$PY" "$FOLDER"
status=$?

echo
if [[ $status -eq 0 ]]; then
  echo "🎉 Готово. Открываю папку в Finder…"
  open "$FOLDER"
else
  echo "⚠️  Что-то пошло не так (код $status). Скрол вверх, посмотри лог."
fi

read -n 1 -s -r -p "Нажми любую клавишу, чтобы закрыть окно..."
