"""Exercise the *frozen* app, Tk, scientific libraries and native tools offline."""
from pathlib import Path
import json
import tempfile
import traceback


def self_test(report: Path):
    report.parent.mkdir(parents=True, exist_ok=True)
    results = {"ok": False}
    try:
        import tkinter as tk
        import numpy as np
        import soundfile as sf
        import align_audio
        from app_runtime import TOOLS, tool_path
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        results["tools"] = {name: tool_path(name) for name in TOOLS}
        with tempfile.TemporaryDirectory(prefix="replace-audio-check-") as temp:
            folder = Path(temp) / "Проверка с пробелами"
            folder.mkdir()
            sr = 16000
            duration = 72
            rng = np.random.default_rng(42)
            envelope = np.repeat(rng.uniform(0.01, 0.8, duration * 10), sr // 10)
            samples = (envelope * rng.normal(0, 0.15, len(envelope))).astype("float32")
            wav = folder / "чистый звук.wav"
            sf.write(wav, samples, sr)
            video = folder / "видео.mp4"
            align_audio.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=5",
                             "-i", str(wav), "-t", str(duration), "-c:v", "mpeg4", "-c:a", "aac", str(video)])
            align_audio.main([str(folder), "--chunks", "2"])
            output = folder / "видео__synced.mp4"
            assert output.is_file(), "No output video"
            assert abs(align_audio.probe_duration(output) - duration) < 0.2
            aligned = Path(temp) / "aligned.wav"
            align_audio.extract_mono_wav(output, aligned)
            env_in, fps = align_audio.load_envelope(wav)
            env_out, _ = align_audio.load_envelope(aligned)
            lag, score = align_audio.xcorr_lag(env_in, env_out, fps * 2)
            results.update(lag_seconds=lag / fps, score=score)
            assert abs(lag / fps) <= 0.05, f"Alignment drift: {lag / fps}s"
            assert score > 0.8, f"Unexpected audio content: {score}"
            # Refuse to overwrite an existing output.
            before = output.stat().st_size
            try:
                align_audio.main([str(folder), "--chunks", "2"])
            except SystemExit:
                pass
            else:
                raise AssertionError("Existing output was not protected")
            assert output.stat().st_size == before
            # Compare compressed video packets: packaging must not change image quality.
            def video_hash(path):
                return align_audio.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
                                        "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-"], capture=True).stdout
            assert video_hash(video) == video_hash(output), "Video was modified"
        results["ok"] = True
    except BaseException:
        results["error"] = traceback.format_exc()
        raise
    finally:
        report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
