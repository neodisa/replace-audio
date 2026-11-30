"""Exercise the frozen GUI runtime and processing worker, entirely offline."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import traceback


def self_test(report: Path):
    report = report.resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    results = {"ok": False, "cases": []}
    try:
        import tkinter as tk
        import numpy as np
        import soundfile as sf
        import align_audio
        from app_runtime import TOOLS, process_options, tool_path, worker_command
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        results["tools"] = {name: tool_path(name) for name in TOOLS}
        with tempfile.TemporaryDirectory(prefix="replace-audio-check-") as temp:
            base = Path(temp)
            sr, duration = 16000, 72
            rng = np.random.default_rng(42)
            envelope = np.repeat(rng.uniform(0.01, 0.8, duration * 10), sr // 10)
            samples = (envelope * rng.normal(0, 0.15, len(envelope))).astype("float32")
            reference = base / "reference.wav"
            sf.write(reference, samples, sr)
            original = base / "original.mp4"
            align_audio.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=5",
                             "-i", str(reference), "-t", str(duration), "-c:v", "mpeg4", "-c:a", "aac", str(original)])
            env_in, fps = align_audio.load_envelope(reference)

            def video_hash(path):
                return align_audio.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
                                        "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-"], capture=True).stdout

            expected_video = video_hash(original)
            cases = [("aligned", 0, "wav"), ("early", -2, "wav"),
                     ("late", 1.5, "wav"), ("mp3", 0, "mp3")]
            for name, delay, extension in cases:
                folder = base / f"Проверка с пробелами {name}"
                folder.mkdir()
                video = folder / "видео.mp4"
                shutil.copyfile(original, video)
                track = samples[int(delay * sr):] if delay >= 0 else np.r_[np.zeros(int(-delay * sr)), samples]
                wav = folder / f"чистый звук.{extension}"
                sf.write(wav, track, sr)
                log = base / f"{name}.log"
                worker = subprocess.run(worker_command(folder, log), timeout=120, **process_options())
                if worker.returncode:
                    raise RuntimeError(log.read_text(encoding="utf-8"))
                output = folder / "видео__synced.mp4"
                assert output.is_file(), f"No output: {name}"
                assert abs(align_audio.probe_duration(output) - duration) < 0.2
                aligned = base / f"{name}.wav"
                align_audio.extract_mono_wav(output, aligned)
                env_out, _ = align_audio.load_envelope(aligned)
                # Exclude the deliberately missing intro/tail for a late recording.
                lag, score = align_audio.xcorr_lag(env_in[3*fps:-3*fps], env_out[3*fps:-3*fps], fps * 3)
                results["cases"].append({"name": name, "lag_seconds": lag / fps, "score": score})
                assert abs(lag / fps) <= 0.05, f"Alignment drift ({name}): {lag / fps}s"
                assert score > 0.8, f"Unexpected audio content ({name}): {score}"
                assert video_hash(output) == expected_video, f"Video was modified: {name}"
                if name == "aligned":
                    # The actual GUI worker must fail safely on an existing result.
                    import hashlib
                    before = hashlib.sha256(output.read_bytes()).digest()
                    retry = subprocess.run(worker_command(folder, log), timeout=30, **process_options())
                    assert retry.returncode != 0, "Existing output was not protected"
                    assert hashlib.sha256(output.read_bytes()).digest() == before
        results["ok"] = True
    except BaseException:
        results["error"] = traceback.format_exc()
        raise
    finally:
        report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
