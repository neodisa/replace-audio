#!/usr/bin/env python3
"""
align_audio.py v3 — заменяет звук в видео на отдельный WAV, компенсируя
плавающий clock-drift через ПОКУСОЧНОЕ выравнивание.

Алгоритм:
  1. Извлечь моно из видео и моно из WAV для анализа.
  2. Грубая кросс-корреляция → стартовый сдвиг.
  3. Бьём общую длительность на N_CHUNKS кусков, в центре каждого меряем
     точный сдвиг WAV относительно видео (окно WINDOW_SEC).
  4. Слабые куски (score<MIN_SCORE) интерполируем по соседям.
  5. Сглаживаем кривую сдвигов скользящим средним.
  6. Пишем timemap для rubberband: пары (src_sec, dst_sec) на границы кусков.
     rubberband сам плавно интерполирует темп между точками.
  7. Растягиваем WAV ОДНИМ проходом rubberband.
  8. Обрезаем под длительность видео, прилепляем к видео без перекодирования.

Использование:
    python3 align_audio.py /path/to/folder
    python3 align_audio.py /path/to/folder --dry-run
    python3 align_audio.py /path/to/folder --keep-tmp
    python3 align_audio.py /path/to/folder --linear      # старый v2-режим
    python3 align_audio.py /path/to/folder --chunks 16   # переопределить N
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile

from app_runtime import tool_path, process_options
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

VIDEO_EXTS = {".mp4", ".mov", ".MP4", ".MOV"}
AUDIO_EXTS = {".wav", ".WAV", ".mp3", ".MP3"}

ANALYSIS_SR = 16000
ENVELOPE_HOP = 160            # 100 Гц огибающей
WINDOW_SEC = 180.0            # ширина корреляционного окна вокруг центра chunk-а (3 мин)
N_CHUNKS_DEFAULT = 12         # 12 кусков на час → ~5 минут на каждый
MIN_SCORE = 0.40              # порог: ниже = chunk считается шумным
MAX_LAG_SEC = 5.0             # ±5с поиска вокруг центра


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(str(c) for c in cmd)}", flush=True)
    cmd = [tool_path(cmd[0]), *cmd[1:]]
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE if capture else sys.stdout,
                          stderr=subprocess.PIPE if capture else sys.stderr,
                          stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                          **process_options())


def need(tool: str) -> None:
    try:
        tool_path(tool)
    except FileNotFoundError as exc:
        sys.exit(str(exc))


def find_inputs(folder: Path) -> tuple[Path, Path]:
    videos = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not p.name.startswith(".")
              and "__synced" not in p.stem]
    audios = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith(".")
              and "__synced" not in p.stem and "__tmp" not in p.stem]
    if len(videos) != 1:
        sys.exit(f"❌ Ожидаю ровно 1 видео в папке, нашёл {len(videos)}: {videos}")
    if len(audios) != 1:
        sys.exit(f"❌ Ожидаю ровно 1 аудио (.wav или .mp3) в папке, нашёл {len(audios)}: {audios}")
    return videos[0], audios[0]


def probe_duration(path: Path) -> float:
    out = run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


def extract_mono_wav(src: Path, dst: Path, sr: int = ANALYSIS_SR) -> None:
    run([
        "ffmpeg", "-y", "-i", str(src),
        "-vn", "-ac", "1", "-ar", str(sr),
        "-c:a", "pcm_s16le", str(dst),
    ])


def decode_to_wav(src: Path, dst: Path) -> None:
    """MP3 → WAV без смены sr/каналов: дальше весь пайплайн (soundfile, rubberband) работает с WAV."""
    run([
        "ffmpeg", "-y", "-i", str(src),
        "-vn", "-c:a", "pcm_s24le", str(dst),
    ])


def load_envelope(wav_path: Path) -> tuple[np.ndarray, int]:
    data, sr = sf.read(str(wav_path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != ANALYSIS_SR:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(sr, ANALYSIS_SR)
        data = resample_poly(data, ANALYSIS_SR // g, sr // g).astype("float32")
        sr = ANALYSIS_SR
    hop = ENVELOPE_HOP
    n = (len(data) // hop) * hop
    frames = data[:n].reshape(-1, hop)
    env = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    env = np.log1p(env * 100.0)
    env = env - env.mean()
    return env.astype("float32"), sr // hop


def xcorr_lag(a: np.ndarray, b: np.ndarray, max_lag: int) -> tuple[int, float]:
    a = a - a.mean()
    b = b - b.mean()
    corr = fftconvolve(a, b[::-1], mode="full")
    center = len(b) - 1
    lo = max(0, center - max_lag)
    hi = min(len(corr), center + max_lag + 1)
    region = corr[lo:hi]
    peak_local = int(np.argmax(region))
    lag = peak_local + (lo - center)
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-12
    score = float(region[peak_local] / denom)
    return lag, score


def coarse_offset(env_video: np.ndarray, env_audio: np.ndarray, fps: int) -> tuple[float, float]:
    max_lag = int(600.0 * fps)
    lag, score = xcorr_lag(env_video, env_audio, max_lag=max_lag)
    return lag / fps, score


def shift_env(env: np.ndarray, samples: int) -> np.ndarray:
    if samples >= 0:
        return np.concatenate([np.zeros(samples, dtype=env.dtype), env])
    return env[-samples:]


def windowed_offset(env_video: np.ndarray, env_audio: np.ndarray,
                    fps: int, center_sec: float, win_sec: float,
                    search_sec: float = MAX_LAG_SEC) -> tuple[float, float]:
    win = int(win_sec * fps)
    half = win // 2
    c = int(center_sec * fps)
    a0, a1 = max(0, c - half), min(len(env_video), c + half)
    b0, b1 = max(0, c - half), min(len(env_audio), c + half)
    a = env_video[a0:a1]
    b = env_audio[b0:b1]
    if len(a) < fps * 10 or len(b) < fps * 10:
        return 0.0, 0.0
    lag, score = xcorr_lag(a, b, max_lag=int(search_sec * fps))
    return lag / fps, score


def measure_chunks(env_v: np.ndarray, env_a_aligned: np.ndarray, fps: int,
                   dur_common: float, n_chunks: int) -> list[dict]:
    """Замер сдвига в центре каждого chunk-а. Возвращает список словарей."""
    chunk_len = dur_common / n_chunks
    win_sec = min(WINDOW_SEC, chunk_len * 1.2)
    print(f"\n— Замеры по {n_chunks} кускам (chunk_len ≈ {chunk_len:.1f}с, win = {win_sec:.0f}с):")
    results = []
    for i in range(n_chunks):
        center = (i + 0.5) * chunk_len
        off, sc = windowed_offset(env_v, env_a_aligned, fps, center, win_sec)
        results.append({
            "i": i,
            "center": center,
            "shift": off,    # residual поверх coarse-сдвига
            "score": sc,
        })
        flag = "OK" if sc >= MIN_SCORE else "WEAK"
        print(f"  chunk {i:2d}  t={center:7.1f}с  shift={off:+.4f}с  score={sc:.3f}  [{flag}]")
    return results


def fill_weak_chunks(chunks: list[dict]) -> None:
    """Слабые chunks замещаем линейной интерполяцией по соседним хорошим."""
    n = len(chunks)
    good_idx = [i for i, c in enumerate(chunks) if c["score"] >= MIN_SCORE]
    if len(good_idx) < 2:
        sys.exit("❌ Недостаточно совпадений звука. Проверьте, что видео и аудио — одна запись.")
    for i, c in enumerate(chunks):
        if c["score"] >= MIN_SCORE:
            continue
        # ищем ближайших хороших слева и справа
        left = max([g for g in good_idx if g < i], default=None)
        right = min([g for g in good_idx if g > i], default=None)
        if left is not None and right is not None:
            t = (i - left) / (right - left)
            c["shift"] = chunks[left]["shift"] * (1 - t) + chunks[right]["shift"] * t
            c["interpolated"] = True
            print(f"  → chunk {i:2d}: интерполировал между {left} и {right} → shift={c['shift']:+.4f}с")
        elif left is not None:
            c["shift"] = chunks[left]["shift"]
            c["interpolated"] = True
            print(f"  → chunk {i:2d}: продлил влево от {left} → shift={c['shift']:+.4f}с")
        elif right is not None:
            c["shift"] = chunks[right]["shift"]
            c["interpolated"] = True
            print(f"  → chunk {i:2d}: продлил вправо от {right} → shift={c['shift']:+.4f}с")


def smooth_chunks(chunks: list[dict], width: int = 3) -> None:
    """Скользящее среднее по shift, чтобы убрать дёрганья на границах."""
    shifts = np.array([c["shift"] for c in chunks])
    n = len(shifts)
    smoothed = shifts.copy()
    half = width // 2
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        smoothed[i] = shifts[lo:hi].mean()
    for i, c in enumerate(chunks):
        c["shift_smooth"] = float(smoothed[i])


def build_timemap(chunks: list[dict], coarse_sec: float, dur_common: float,
                  dur_ext: float, out_path: Path) -> tuple[float, float, float]:
    """Map external-audio time to video time without applying the offset twice.

    Cross-correlation gives the delay to ADD to the external track, so the
    source time at video time t is t - coarse - residual. Trim external lead-in,
    stretch only the overlapping material, then add any missing video lead-in
    once during muxing. Rubber Band's timemap uses coordinates relative to the
    trimmed audio, not absolute video time.
    """
    times = np.array([0.0, *[c["center"] for c in chunks], dur_common])
    shifts = np.array([chunks[0]["shift_smooth"],
                       *[c["shift_smooth"] for c in chunks], chunks[-1]["shift_smooth"]])
    sources = times - coarse_sec - shifts
    if np.any(np.diff(sources) <= 0) or np.any(np.diff(times) <= 0):
        sys.exit("❌ Не удалось построить последовательную карту синхронизации.")
    begin = float(np.interp(0.0, sources, times)) if sources[0] < 0 else 0.0
    end = float(np.interp(dur_ext, sources, times)) if sources[-1] > dur_ext else dur_common
    if end <= begin or sources[-1] <= 0 or sources[0] >= dur_ext:
        sys.exit("❌ У записей нет общего участка.")
    knots = [begin, *[float(t) for t in times if begin < t < end], end]
    lead_trim = max(0.0, float(np.interp(begin, times, sources)))
    with out_path.open("w", encoding="utf-8") as f:
        for t in knots:
            source = max(0.0, float(np.interp(t, times, sources)) - lead_trim)
            f.write(f"{source:.9f} {t - begin:.9f}\n")
    duration = end - begin
    print(f"  timemap: {len(knots)} точек, trim={lead_trim:.3f}с, delay={begin:.3f}с")
    return lead_trim, duration, begin


def seconds_timemap_to_samples(seconds_file: Path, samples_file: Path, sr: int) -> None:
    """Конвертируем timemap из секунд в сэмплы."""
    with open(seconds_file) as fin, open(samples_file, "w") as fout:
        for line in fin:
            parts = line.strip().split()
            if len(parts) != 2:
                continue
            src_sec = float(parts[0])
            dst_sec = float(parts[1])
            fout.write(f"{int(round(src_sec * sr))} {int(round(dst_sec * sr))}\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Replace video audio with external WAV, fixing variable clock-drift.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--keep-tmp", action="store_true")
    parser.add_argument("--linear", action="store_true",
                        help="Использовать v2-режим: одна растяжка на весь файл")
    parser.add_argument("--chunks", type=int, default=None,
                        help=f"Сколько кусков (по умолчанию до {N_CHUNKS_DEFAULT}, по длине записи)")
    args = parser.parse_args(argv)
    if args.chunks is not None and args.chunks < 2:
        parser.error("--chunks должен быть не меньше 2")

    folder: Path = args.folder.expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"❌ Не папка: {folder}")

    for tool in ("ffmpeg", "ffprobe"):
        need(tool)
    if not args.dry_run:
        need("rubberband")

    video, ext_audio = find_inputs(folder)
    out_video = folder / f"{video.stem}__synced.mp4"
    if not args.dry_run and out_video.exists():
        sys.exit(f"❌ Результат уже существует: {out_video}. Переместите его перед повторным запуском.")
    print(f"🎬 Видео: {video.name}")
    print(f"🎙  Аудио: {ext_audio.name}")

    with tempfile.TemporaryDirectory(prefix="align_") as tmpdir:
        tmp = Path(tmpdir)

        if ext_audio.suffix.lower() != ".wav":
            print(f"\n— Декодирую {ext_audio.suffix} в WAV…")
            decoded = tmp / "ext_decoded.wav"
            decode_to_wav(ext_audio, decoded)
            ext_audio = decoded

        dur_v = probe_duration(video)
        dur_a = probe_duration(ext_audio)
        print(f"   длительности: видео {dur_v:.3f}с, аудио {dur_a:.3f}с (Δ={dur_a-dur_v:+.3f}с)")

        # узнаём sr внешнего wav
        info = sf.info(str(ext_audio))
        ext_sr = info.samplerate
        print(f"   ext_audio sr={ext_sr} Hz, channels={info.channels}")

        v_wav = tmp / "video_audio.wav"
        a_wav = tmp / "ext_audio.wav"

        print("\n— Извлекаю моно из видео…")
        extract_mono_wav(video, v_wav)
        print("— Готовлю моно из внешнего wav…")
        extract_mono_wav(ext_audio, a_wav)

        print("\n— Считаю огибающие (лог-RMS на 100 Гц)…")
        env_v, fps = load_envelope(v_wav)
        env_a, _ = load_envelope(a_wav)

        print("\n— Грубый сдвиг по всей длине:")
        coarse, coarse_score = coarse_offset(env_v, env_a, fps)
        print(f"  coarse = {coarse:+.3f}с (score={coarse_score:.3f})")

        env_a_aligned = shift_env(env_a, int(round(coarse * fps)))
        dur_common = min(dur_v, len(env_a_aligned) / fps)

        if args.chunks is None:
            args.chunks = min(N_CHUNKS_DEFAULT, max(2, int(dur_common // 30)))
        if dur_common < args.chunks * 30:
            sys.exit(f"❌ Материал слишком короткий для {args.chunks} кусков по 30+ секунд.")

        if args.linear:
            print("\n— РЕЖИМ: linear (v2). Один коэффициент на весь файл.")
            # Быстрая копия v2: 7 точек + slope
            ts = np.linspace(30, dur_common - 30, 7)
            shifts = []
            for t in ts:
                off, sc = windowed_offset(env_v, env_a_aligned, fps, float(t), 40.0)
                print(f"  t={t:6.1f}с  residual={off:+.4f}с  score={sc:.3f}")
                if sc >= 0.4:
                    shifts.append((t, off))
            if len(shifts) < 3:
                sys.exit("❌ Слишком мало надёжных точек.")
            ts_g = np.array([t for t, _ in shifts])
            offs_g = np.array([o for _, o in shifts])
            slope, intercept = np.polyfit(ts_g, offs_g, 1)
            ppm = slope * 1e6
            print(f"\n📐 linear: slope={ppm:+.1f} ppm, intercept={intercept*1000:+.1f} мс")
            speed_ratio = 1.0 - slope
            time_ratio = 1.0 / speed_ratio
            final_shift = (coarse + intercept) * time_ratio

            if args.dry_run:
                return

            stretched = tmp / "stretched.wav"
            run(["rubberband", "--time", f"{time_ratio:.9f}", "--fine", "-q",
                 str(ext_audio), str(stretched)])
        else:
            # v3 chunked
            print(f"\n— РЕЖИМ: chunked (v3), {args.chunks} кусков.")
            chunks = measure_chunks(env_v, env_a_aligned, fps, dur_common, args.chunks)
            fill_weak_chunks(chunks)
            smooth_chunks(chunks, width=3)
            print("\n— Сглаженные сдвиги:")
            for c in chunks:
                tag = "★" if c.get("interpolated") else " "
                print(f"  chunk {c['i']:2d}  t={c['center']:7.1f}с  "
                      f"shift={c['shift']:+.4f}с → smoothed={c['shift_smooth']:+.4f}с {tag}")

            # Готовим timemap
            tm_sec = tmp / "timemap_sec.txt"
            tm_samp = tmp / "timemap.txt"
            lead_trim, dst_dur, head_silence = build_timemap(chunks, coarse, dur_common, dur_a, tm_sec)
            print(f"  lead_trim = {lead_trim:.3f}с, dst_dur = {dst_dur:.3f}с, head_silence = {head_silence:.3f}с")

            if args.dry_run:
                print("\n(dry-run) skip rubberband.")
                return

            # Обрезаем lead-in из внешнего WAV (заранее, чтобы rubberband видел только нужное)
            trimmed = tmp / "ext_trimmed.wav"
            run([
                "ffmpeg", "-y",
                "-ss", f"{lead_trim:.6f}",
                "-i", str(ext_audio),
                "-c:a", "pcm_s24le",
                str(trimmed),
            ])
            t_info = sf.info(str(trimmed))
            print(f"  trimmed: {t_info.duration:.3f}с at {t_info.samplerate} Hz")

            # timemap → сэмплы (на частоте trimmed)
            seconds_timemap_to_samples(tm_sec, tm_samp, t_info.samplerate)
            print(f"  timemap в сэмплах:")
            with open(tm_samp) as f:
                print("    " + f.read().replace("\n", "\n    "))

            # rubberband -M требует ещё и overall stretch factor через -D/-t.
            # -D задаёт целевую длительность в секундах — это ровно dst_dur (= dur_common).
            stretched = tmp / "stretched.wav"
            run([
                "rubberband",
                "-M", str(tm_samp),                 # variable-rate timemap
                "-D", f"{dst_dur:.6f}",             # target duration in seconds
                "--fine",
                "-q",
                str(trimmed), str(stretched),
            ])
            # Добавляем недостающий начальный участок один раз.
            final_shift = head_silence

        # 3. Финальная сборка mp4
        af = []
        if final_shift < 0:
            af.append(f"atrim=start={-final_shift:.6f}")
            af.append("asetpts=PTS-STARTPTS")
        elif final_shift > 0:
            ms = int(round(final_shift * 1000))
            af.append(f"adelay={ms}|{ms}")
        af.append(f"atrim=end={dur_v:.6f}")
        af.append("asetpts=PTS-STARTPTS")
        af.append(f"apad=whole_dur={dur_v:.6f}")
        af_str = ",".join(af)

        print("\n— Финальная сборка mp4 (видеопоток без перекодирования)…")
        with tempfile.TemporaryDirectory(prefix=".replace-audio-", dir=folder) as output_tmp:
            staged_video = Path(output_tmp) / "result.mp4"
            run([
                "ffmpeg", "-y",
                "-i", str(video),
                "-i", str(stretched),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-af", af_str,
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "256k",
                "-movflags", "+faststart",
                str(staged_video),
            ])
            # Never overwrite an existing result, including one created by another instance.
            # A hard link atomically fails if the destination has appeared meanwhile.
            try:
                import os
                os.link(staged_video, out_video)
            except FileExistsError:
                sys.exit(f"❌ Результат уже существует: {out_video}")
            except OSError:
                # FAT/exFAT does not support hard links. Exclusive creation preserves safety.
                created = False
                try:
                    with out_video.open("xb") as target:
                        created = True
                        with staged_video.open("rb") as source:
                            shutil.copyfileobj(source, target)
                except FileExistsError:
                    sys.exit(f"❌ Результат уже существует: {out_video}")
                except BaseException:
                    if created:
                        out_video.unlink(missing_ok=True)
                    raise


        print(f"\n✅ Готово: {out_video}")
        if args.keep_tmp:
            keep = folder / "_align_tmp"
            keep.mkdir(exist_ok=True)
            for p in tmp.iterdir():
                if p.is_file():
                    shutil.copy2(p, keep / p.name)
            print(f"   tmp сохранён в {keep}")


if __name__ == "__main__":
    main()
