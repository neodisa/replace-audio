"""Desktop entry point; the same executable also runs an isolated processing worker."""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import traceback

from app_runtime import VERSION, TOOLS, log_directory, open_folder, process_options, tool_path, worker_command


def process(folder: str, log: str | None, extra: list[str]) -> int:
    import align_audio
    stream = open(log, "w", encoding="utf-8", buffering=1) if log else None
    old_stdout, old_stderr = sys.stdout, sys.stderr
    if stream:
        sys.stdout = sys.stderr = stream
    try:
        align_audio.main([folder, *extra])
        return 0
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        print(exc.code, file=sys.stderr)
        return 1
    except Exception:
        traceback.print_exc()
        return 1
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr
        if stream:
            stream.close()


def launch_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText

    root = tk.Tk()
    root.title("Replace Audio")
    root.geometry("740x540")
    root.minsize(620, 480)
    outer = ttk.Frame(root, padding=24)
    outer.pack(fill="both", expand=True)
    outer.columnconfigure(0, weight=1)
    outer.rowconfigure(6, weight=1)
    ttk.Label(outer, text="Чистый звук для вашего видео", font=("", 21, "bold")).grid(
        row=0, column=0, sticky="w", pady=(0, 10))
    ttk.Label(outer, text="Выберите папку с одним видео MP4/MOV и одним аудио WAV/MP3.\n"
              "Программа совместит записи и сохранит отдельное видео с новым звуком.",
              wraplength=650).grid(row=1, column=0, sticky="w", pady=(0, 20))
    folder = tk.StringVar()
    row = ttk.Frame(outer)
    row.grid(row=2, column=0, sticky="ew")
    row.columnconfigure(0, weight=1)
    entry = ttk.Entry(row, textvariable=folder)
    entry.grid(row=0, column=0, sticky="ew", padx=(0, 10), ipady=7)
    choose = ttk.Button(row, text="Выбрать папку…")
    choose.grid(row=0, column=1, ipady=7)
    status = tk.StringVar(value="Исходные файлы сохранятся. Интернет для обработки не нужен.")
    ttk.Label(outer, textvariable=status, wraplength=650).grid(row=3, column=0, sticky="w", pady=12)
    actions = ttk.Frame(outer)
    actions.grid(row=4, column=0, sticky="ew")
    start = ttk.Button(actions, text="Обработать", state="disabled")
    start.pack(side="left", ipady=7)
    reveal = ttk.Button(actions, text="Открыть папку результата", state="disabled")
    reveal.pack(side="left", padx=10, ipady=7)
    progress = ttk.Progressbar(outer, mode="indeterminate")
    progress.grid(row=5, column=0, sticky="ew", pady=16)
    details = ScrolledText(outer, height=10, wrap="word", state="disabled", font=("TkFixedFont", 11))
    details.grid(row=6, column=0, sticky="nsew")
    ttk.Label(outer, text=f"Replace Audio {VERSION} · Обработка на этом компьютере").grid(
        row=7, column=0, sticky="w", pady=(12, 0))
    running = None
    reader = None
    result_folder = None

    def append(text):
        details.configure(state="normal")
        details.insert("end", text)
        details.see("end")
        details.configure(state="disabled")

    def pick():
        selected = filedialog.askdirectory(title="Папка с видео и аудио", parent=root)
        if selected:
            folder.set(selected)

    def changed(*_):
        if running is None:
            start.configure(state="normal" if folder.get().strip() else "disabled")

    def begin():
        nonlocal running, reader, result_folder
        selected = Path(folder.get()).expanduser().resolve()
        try:
            from align_audio import find_inputs
            if not selected.is_dir():
                raise ValueError("Выберите существующую папку.")
            video, _ = find_inputs(selected)
            if selected.joinpath(f"{video.stem}__synced.mp4").exists():
                raise ValueError("Готовое видео уже есть в этой папке. Переместите или переименуйте его перед повторной обработкой.")
            for name in TOOLS:
                tool_path(name)
            log = log_directory() / f"replace-audio-{datetime.now():%Y%m%d-%H%M%S-%f}.log"
            log.touch()
            running = subprocess.Popen(worker_command(selected, log), **process_options())
            reader = log.open(encoding="utf-8", errors="replace")
        except (Exception, SystemExit) as exc:
            messagebox.showerror("Не получилось начать", str(exc), parent=root)
            return
        result_folder = selected
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.configure(state="disabled")
        append(f"Журнал: {log}\n")
        for widget in (start, choose, entry, reveal):
            widget.configure(state="disabled")
        status.set("Обрабатываю запись… Это может занять несколько минут.")
        progress.start(15)
        root.after(150, poll)

    def poll():
        nonlocal running, reader
        # A regular log file avoids pipe deadlocks and preserves diagnostics.
        append(reader.read(64 * 1024))
        code = running.poll()
        if code is None:
            root.after(150, poll)
            return
        append(reader.read())
        reader.close()
        reader = None
        running = None
        progress.stop()
        for widget in (choose, entry):
            widget.configure(state="normal")
        changed()
        if code == 0:
            status.set("Готово. Видео с новым звуком сохранено рядом с исходным: …__synced.mp4")
            reveal.configure(state="normal")
        else:
            status.set("Обработка не завершена. Подробности — в журнале ниже.")
            messagebox.showerror("Ошибка обработки", "Не получилось сохранить результат. Посмотрите журнал в окне программы.", parent=root)

    def close():
        if running is not None:
            messagebox.showinfo("Идёт обработка", "Дождитесь окончания обработки, затем закройте программу.", parent=root)
        else:
            root.destroy()

    choose.configure(command=pick)
    start.configure(command=begin)
    reveal.configure(command=lambda: open_folder(result_folder))
    folder.trace_add("write", changed)
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()


def main() -> int:
    # A windowed Windows executable has no stdio unless explicitly supplied.
    import os
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = sys.stdout
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Replace Audio")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--process", metavar="FOLDER")
    parser.add_argument("--log")
    parser.add_argument("--self-test", metavar="REPORT")
    args, extra = parser.parse_known_args()
    if args.self_test:
        from release_smoke import self_test
        self_test(Path(args.self_test))
        return 0
    if args.process:
        return process(args.process, args.log, extra)
    if extra or args.log:
        parser.error("Неизвестные параметры")
    launch_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
