"""自检：不需要 ComfyUI，直接跑。

    python_embeded\\python.exe tests\\test_audio_duration.py

会生成 0.8s 静音 + 11.43s 有声 + 0.9s 静音 的 wav 与 mp3，
验证文件时长、演唱区间、17 帧对齐三件事。
"""

import os
import subprocess
import sys
import tempfile

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import __init__ as node  # noqa: E402

SR = 32000
HEAD, BODY, TAIL = 0.8, 11.43, 0.9


def make_audio(tmp):
    n_head, n_body, n_tail = int(HEAD * SR), int(BODY * SR), int(TAIL * SR)
    t = np.arange(n_body) / SR
    body = 0.28 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    wav = np.concatenate([np.zeros(n_head), body, np.zeros(n_tail)]).astype(np.float32)
    wav_path = os.path.join(tmp, "test_11s43.wav")
    sf.write(wav_path, wav, SR)
    return wav_path, wav


def to_mp3(wav_path, tmp):
    ffmpeg = "ffmpeg"
    out = os.path.join(tmp, "test_11s43.mp3")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", wav_path, "-b:a", "192k", out], check=True)
    return out


def main():
    tmp = tempfile.mkdtemp(prefix="h3aud_")
    wav_path, wav = make_audio(tmp)
    mp3_path = to_mp3(wav_path, tmp)
    ok = True

    total = (HEAD + BODY + TAIL)
    print(f"[make] wav={wav_path}  expected file length={total:.3f}s")

    for path in (wav_path, mp3_path):
        dur, backend = node._file_duration(path)
        delta = abs(dur - total)
        flag = "OK" if delta < 0.08 else "FAIL"
        ok &= flag == "OK"
        print(f"[file-duration] {os.path.basename(path):16s} {dur:.3f}s via {backend:10s} delta={delta:+.3f}s {flag}")

    audio = {"waveform": wav.reshape(1, 1, -1), "sample_rate": SR}  # [B, C, T]

    d = node.H3AudioDuration()
    duration, frames, report = d.run(audio, fps=24)
    print(f"[H3AudioDuration] {duration}s frames={frames} | {report}")
    ok &= abs(duration - total) < 1e-3

    trimmed = d.run(audio, trim_head=HEAD, trim_tail=TAIL, fps=24)
    print(f"[H3AudioDuration+trim] {trimmed[0]}s frames={trimmed[1]} | {trimmed[2]}")
    ok &= abs(trimmed[0] - BODY) < 0.05

    span_node = node.H3AudioSingSpan()
    start, end, span, span_frames, span_report = span_node.run(audio, threshold_db=-40.0, fps=24)
    print(f"[H3AudioSingSpan] {span_report}")
    ok &= abs(start - HEAD) < 0.06 and abs(end - total + TAIL) < 0.06 and abs(span - BODY) < 0.1

    align = node.H3DurationAlign()
    for probe in (11.43, 13.13, 15.0, 5.0):
        sec, fr, rep = align.run(probe, fps=24, block=17, offset=5)
        print(f"[align] {rep}")
        ok &= fr % 17 == 5 or fr == 5

    # 与工作流原表达式逐值比对
    def expr(a, fps=24, block=17, offset=5):
        f = max(5, round(a * fps))
        return f + (offset - f % block) % block

    same = all(align.run(p)[1] == expr(p) for p in (11.43, 13.13, 14.1, 11.33, 16.0, 4.2))
    print(f"[align] 与工作流表达式一致性: {'OK' if same else 'FAIL'}")
    ok &= same

    print("\nRESULT:", "ALL PASS" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
