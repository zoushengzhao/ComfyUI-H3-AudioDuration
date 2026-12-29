"""H3 Audio Duration — 从音频取时长，直接喂 Float (Duration)。

四个节点：
  H3AudioDuration      音频对象(AUDIO) -> FLOAT 秒（可剪头尾）
  H3AudioFileDuration  文件路径        -> FLOAT 秒
  H3AudioSingSpan      音频对象(AUDIO) -> 有效演唱起止（去静音）
  H3DurationAlign      秒 -> 对齐到 H3 的 17 帧网格后的真实秒数

不依赖 comfy 包，可单独用 python 跑测试。
"""

import math
import os

import numpy as np

CAT = "MiniMax H3/Audio"


# ---------------------------------------------------------------- helpers
def _audio_len(audio):
    """返回 (秒, 采样率)，兼容 {'waveform','sample_rate'} 与 torch tensor。"""
    if isinstance(audio, dict):
        wav = audio.get("waveform")
        sr = audio.get("sample_rate")
        if wav is not None and sr:
            t = wav.shape[-1] if hasattr(wav, "shape") else len(wav)
            return float(t) / float(sr), float(sr)
    if hasattr(audio, "shape"):  # 裸 tensor [B, C, T]
        raise ValueError("需要 AUDIO 对象（含 sample_rate），裸张量无法换算秒数")
    raise ValueError(f"无法识别的音频类型: {type(audio)!r}")


def _audio_mono_np(audio):
    wav = audio["waveform"] if isinstance(audio, dict) else audio
    if hasattr(wav, "detach"):
        wav = wav.detach().cpu().numpy()
    wav = np.asarray(wav, dtype=np.float32)
    if wav.ndim == 3:
        wav = wav[0]
    if wav.ndim == 2:
        wav = wav.mean(axis=0)
    return wav.reshape(-1)


def _file_duration(path):
    """优先 soundfile，其次 av。两者都读不了就报错，不猜。"""
    errors = []
    try:
        import soundfile as sf
        info = sf.info(path)
        if info.frames and info.samplerate:
            return float(info.frames) / float(info.samplerate), "soundfile"
    except Exception as exc:  # noqa: BLE001
        errors.append(f"soundfile: {exc}")
    try:
        import av
        with av.open(path) as container:
            if container.duration is not None:
                return float(container.duration) / 1_000_000.0, "av"
            for stream in container.streams.audio:
                if stream.duration and stream.time_base:
                    return float(stream.duration * stream.time_base), "av-stream"
    except Exception as exc:  # noqa: BLE001
        errors.append(f"av: {exc}")
    raise RuntimeError(f"读不到 {os.path.basename(path)} 的时长 -> " + " | ".join(errors))


# ---------------------------------------------------------------- nodes
class H3AudioDuration:
    """音频对象 -> 秒数。trim_head / trim_tail 用来扣掉首尾静音或留白。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {"audio": ("AUDIO",)},
            "optional": {
                "trim_head": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 600.0, "step": 0.01,
                                        "tooltip": "从开头扣掉多少秒（例如 mp3 自带的气口）"}),
                "trim_tail": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 600.0, "step": 0.01,
                                        "tooltip": "从结尾扣掉多少秒"}),
                "fps": ("INT", {"default": 24, "min": 1, "max": 120}),
            },
        }

    RETURN_TYPES = ("FLOAT", "INT", "STRING")
    RETURN_NAMES = ("duration", "frames", "report")
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "把 AUDIO 的实际时长输出成 FLOAT，可接 Float (Duration) 或 H3 的 length。"

    def run(self, audio, trim_head=0.0, trim_tail=0.0, fps=24):
        total, sr = _audio_len(audio)
        effective = max(0.0, total - float(trim_head) - float(trim_tail))
        frames = int(round(effective * fps))
        report = (
            f"file={total:.3f}s sr={int(sr)}Hz "
            f"trim=-{float(trim_head):.2f}-{float(trim_tail):.2f} "
            f"effective={effective:.3f}s frames@{fps}={frames}"
        )
        return (round(effective, 4), frames, report)


class H3AudioFileDuration:
    """不给音频对象时，直接读文件路径。指向 ComfyUI/input 下的相对路径也认。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {"path": ("STRING", {"default": "", "multiline": False})},
            "optional": {"fps": ("INT", {"default": 24, "min": 1, "max": 120})},
        }

    RETURN_TYPES = ("FLOAT", "INT", "STRING")
    RETURN_NAMES = ("duration", "frames", "report")
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "从 mp3/wav 文件直接读时长（soundfile 优先，av 兜底）。"

    def run(self, path, fps=24):
        if not path:
            raise ValueError("path 为空：填绝对路径，或 ComfyUI/input 下的相对路径")
        resolved = path
        if not os.path.isabs(resolved) or not os.path.exists(resolved):
            try:
                import folder_paths  # 只在 ComfyUI 里可用
                resolved = folder_paths.get_annotated_filepath(path)
            except Exception:  # noqa: BLE001
                resolved = path
        if not os.path.exists(resolved):
            raise FileNotFoundError(f"文件不存在: {resolved}")
        duration, backend = _file_duration(resolved)
        frames = int(round(duration * fps))
        return (round(duration, 4), frames, f"{os.path.basename(resolved)} {duration:.3f}s via {backend} frames@{fps}={frames}")


class H3AudioSingSpan:
    """去静音，返回真正的演唱区间。用来判断 mp3 的"文件长度"和"该唱的长度"差多少。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "audio": ("AUDIO",),
                "threshold_db": ("FLOAT", {"default": -40.0, "min": -80.0, "max": 0.0, "step": 1.0,
                                           "tooltip": "低于这个电平算静音，-40dB 对干声够用"}),
            },
            "optional": {
                "pad": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 10.0, "step": 0.01}),
                "fps": ("INT", {"default": 24, "min": 1, "max": 120}),
            },
        }

    RETURN_TYPES = ("FLOAT", "FLOAT", "FLOAT", "INT", "STRING")
    RETURN_NAMES = ("start", "end", "span", "frames", "report")
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "按 RMS 电平找头尾有声段，输出演唱起止时间与跨度。"

    def run(self, audio, threshold_db=-40.0, pad=0.0, fps=24):
        total, sr = _audio_len(audio)
        mono = _audio_mono_np(audio)
        win = max(64, int(round(0.02 * sr)))  # 20ms
        usable = (len(mono) // win) * win
        if usable == 0:
            raise ValueError("音频太短，无法分析")
        rms = np.sqrt(np.mean(mono[:usable].reshape(-1, win) ** 2, axis=1) + 1e-12)
        db = 20.0 * np.log10(rms + 1e-12)
        voiced = np.where(db > float(threshold_db))[0]
        if voiced.size == 0:
            raise ValueError(f"整段都低于 {threshold_db} dB，阈值调低或换干声素材")
        start = max(0.0, voiced[0] * win / sr - float(pad))
        end = min(total, (voiced[-1] + 1) * win / sr + float(pad))
        span = max(0.0, end - start)
        frames = int(round(span * fps))
        report = (
            f"threshold={threshold_db}dB file={total:.3f}s "
            f"sing=[{start:.3f} -> {end:.3f}] span={span:.3f}s "
            f"head_silence={start:.3f}s tail_silence={total - end:.3f}s"
        )
        return (round(start, 4), round(end, 4), round(span, 4), frames, report)


class H3DurationAlign:
    """把任意秒数对齐到 H3 的 17 帧网格，输出"真正会渲出来的秒数"。

    与工作流里的表达式等价：
        max(5, round(d*fps)) + (offset - max(5, round(d*fps)) % block) % block
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "duration": ("FLOAT", {"default": 11.43, "min": 0.0, "max": 60.0, "step": 0.01}),
            },
            "optional": {
                "fps": ("INT", {"default": 24, "min": 1, "max": 120}),
                "block": ("INT", {"default": 17, "min": 1, "max": 64}),
                "offset": ("INT", {"default": 5, "min": 0, "max": 64}),
            },
        }

    RETURN_TYPES = ("FLOAT", "INT", "STRING")
    RETURN_NAMES = ("aligned_seconds", "frames", "report")
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "预览 H3 帧数取整后的实际时长，避免以为 11.43 就真出 11.43。"

    def run(self, duration, fps=24, block=17, offset=5):
        frames = max(5, int(round(float(duration) * int(fps))))
        frames += (int(offset) - frames % int(block)) % int(block)
        seconds = frames / float(fps)
        report = f"input={duration:.3f}s -> round={int(round(float(duration) * int(fps)))}f -> {frames}f = {seconds:.4f}s ({seconds - float(duration):+.4f}s)"
        return (round(seconds, 4), frames, report)


NODE_CLASS_MAPPINGS = {
    "H3AudioDuration": H3AudioDuration,
    "H3AudioFileDuration": H3AudioFileDuration,
    "H3AudioSingSpan": H3AudioSingSpan,
    "H3DurationAlign": H3DurationAlign,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "H3AudioDuration": "音频时长 (FLOAT)",
    "H3AudioFileDuration": "音频文件时长 (路径)",
    "H3AudioSingSpan": "音频有效演唱区间",
    "H3DurationAlign": "时长对齐 17 帧网格",
}
