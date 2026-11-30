# Replace Audio

Программа для замены звука камеры на отдельную запись WAV/MP3 с автоматической
синхронизацией и компенсацией расхождения часов камеры и рекордера.
Работает локально, без аккаунта, интернета и загрузки записей на сервер.

## Скачать

Готовые сборки: **[GitHub Releases](https://github.com/neodisa/replace-audio/releases/latest)**.

- **Windows 10/11, Intel/AMD 64-bit:** `Replace-Audio-…-windows-x64.zip`.
  Распакуйте весь архив, откройте папку `Replace Audio` и запустите `Replace Audio.exe`.
  Не выносите EXE из этой папки: рядом находятся необходимые компоненты.
- **Mac с Apple Silicon (M1 и новее), macOS 14+:** `Replace-Audio-…-macos-arm64.zip`.
- **Mac с Intel, macOS 14+:** `Replace-Audio-…-macos-x64.zip`.
  Распакуйте архив и перенесите `Replace Audio.app` в «Программы».

Python, FFmpeg и Rubber Band уже внутри. Homebrew и отдельная установка библиотек
для готовой сборки не нужны. Архив `native-sources` нужен разработчикам, не для запуска.

Первый выпуск не подписан сертификатами Apple/Microsoft и не прошёл Apple notarization.
Система может предупредить о неизвестном разработчике. Для скачанной из этого репозитория
Mac-версии разрешение открытия доступно в «Системные настройки → Конфиденциальность и
безопасность → Всё равно открыть» после первой попытки запуска. На Windows может
появиться SmartScreen. Проверяйте источник и SHA-256 архива; отключать защиту системы
целиком не требуется. Управляемый организацией компьютер может запрещать такой запуск.

## Использование

1. Положите в одну папку одно видео `.mp4`/`.mov` и одну запись `.wav`/`.mp3` того же события.
2. Откройте приложение, выберите эту папку и нажмите **«Обработать»**.
3. После завершения нажмите **«Открыть папку результата»**.

Результат — `<имя видео>__synced.mp4`. Исходные файлы сохраняются; существующий
результат не перезаписывается. Для повторного запуска переместите или переименуйте его.
Окно показывает журнал обработки. Во время работы дождитесь завершения перед закрытием.

Видео не перекодируется, звук сохраняется в AAC 256 кбит/с. MP3 предварительно
декодируется в WAV. Если внешний звук начинается позже видео, непокрытое начало
будет тихим. Для синхронизации нужен различимый звук камеры и совпадающая внешняя запись.
При недостаточном совпадении программа остановится с объяснением.

По умолчанию анализируются от 2 до 12 участков в зависимости от длины записи.
Минимальная длительность общего участка — 1 минута. Число участков можно
переопределить в командной строке через `--chunks`.
Оставьте свободное место для временных WAV, промежуточного звука и готового видео.
На длинных записях обработка может занимать несколько минут и больше.

Журналы: `~/Library/Logs/ReplaceAudio` на Mac,
`%LOCALAPPDATA%\ReplaceAudio` на Windows. Журналы могут содержать локальные имена файлов;
программа никуда не отправляет их автоматически.

## Запуск из исходников

Нужен Python 3.12 с Tk, FFmpeg, ffprobe и Rubber Band в PATH.

```sh
python -m venv .venv
# Mac: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Командная строка:

```sh
python align_audio.py /path/to/folder --dry-run
python align_audio.py /path/to/folder --keep-tmp
python align_audio.py /path/to/folder --linear
python align_audio.py /path/to/folder --chunks 2
```

`replace-audio.command` — прежняя Mac-обёртка для запуска из исходников.
Она требует установленных Python, FFmpeg и Rubber Band; готовая `.app` их не требует.

## Сборка и релизы

GitHub Actions собирает и проверяет каждую платформу на своей ОС:
Windows x64, macOS arm64 и macOS x64. На `main` результаты доступны как Actions artifacts.
Релиз по тегу публикуется только после успешных проверок **всех трёх платформ**.

1. Обновите `VERSION` в `app_runtime.py`, версию в `packaging/replace_audio.spec`
   и описание в `RELEASE_NOTES.md`.
2. Дождитесь зелёного workflow для нужного коммита `main`.
3. Создайте и отправьте тег:
   ```sh
   git tag v1.0.0
   git push origin v1.0.0
   ```
4. Workflow прикрепит три ZIP, исходники нативных зависимостей и файлы SHA-256
   к одному GitHub Release. Ссылкой на этот релиз можно делиться.

Локальная сборка (на целевой ОС):

```sh
python -m pip install -r requirements-build.txt
python packaging/fetch_sources.py
bash packaging/build-native.sh
python packaging/collect_licenses.py
python -m PyInstaller --noconfirm --clean packaging/replace_audio.spec
python packaging/package.py --platform macos-arm64
python packaging/check_release.py dist/release/Replace-Audio-1.0.0-macos-arm64.zip
```

Для Mac нужны Xcode Command Line Tools и `pkg-config`; рекомендуется
`MACOSX_DEPLOYMENT_TARGET=14.0`. Windows-шаг `build-native.sh` выполняется внутри
MSYS2 UCRT64 с GCC, make, CMake, Meson, Ninja и pkgconf; точные пакеты перечислены в workflow.
Остальные Python-команды на Windows выполняются обычным Python, не MSYS2 Python.

Нативные утилиты собираются из закреплённых исходников с проверкой SHA-256.
Архив после сборки распаковывается в новое место с кириллицей и пробелами, затем
запускается с очищенным PATH. Проверяются Tk, чтение/запись аудио, синхронизация,
длительность результата, неизменность видеопотока и защита от перезаписи.

## Лицензия

GPL-3.0-or-later. Сведения о компонентах: [THIRD_PARTY.md](THIRD_PARTY.md).
В репозиторий и релизы не включаются личные видео, аудиозаписи или журналы обработки.
