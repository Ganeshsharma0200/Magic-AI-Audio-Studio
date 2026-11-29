"""Real audio editing, voice preprocessing, mastering presets, and WAV/MP3/FLAC export via FFmpeg + scipy/numpy."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from scipy.io import wavfile

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id

MASTERING_PRESETS: Dict[str, Dict[str, Any]] = {
    "youtube": {"target_lufs": -14.0, "true_peak_db": -1.0, "eq": "bass=g=1.5:f=90,treble=g=1.5:f=10000", "comp": "acompressor=threshold=-16dB:ratio=2.5:attack=10:release=120"},
    "podcast": {"target_lufs": -16.0, "true_peak_db": -1.5, "eq": "highpass=f=80,equalizer=f=3000:t=q:w=1.2:g=2.5", "comp": "acompressor=threshold=-18dB:ratio=3.5:attack=5:release=100"},
    "music_streaming": {"target_lufs": -14.0, "true_peak_db": -1.0, "eq": "bass=g=1.0:f=80,treble=g=1.0:f=12000", "comp": "acompressor=threshold=-14dB:ratio=2.0:attack=15:release=150"},
    "voiceover": {"target_lufs": -16.0, "true_peak_db": -1.5, "eq": "highpass=f=85,equalizer=f=2800:t=q:w=1.0:g=2.0", "comp": "acompressor=threshold=-20dB:ratio=3.0:attack=5:release=90"},
    "bhajan": {"target_lufs": -15.0, "true_peak_db": -1.0, "eq": "highpass=f=60,equalizer=f=2500:t=q:w=1.2:g=1.5,aecho=0.8:0.85:45:0.18", "comp": "acompressor=threshold=-18dB:ratio=2.0:attack=20:release=180"},
    "rap": {"target_lufs": -11.0, "true_peak_db": -1.0, "eq": "bass=g=3.0:f=75,equalizer=f=3500:t=q:w=1.2:g=2.0", "comp": "acompressor=threshold=-12dB:ratio=4.0:attack=5:release=80"},
    "cinematic": {"target_lufs": -16.0, "true_peak_db": -1.0, "eq": "bass=g=2.0:f=65,treble=g=1.5:f=11000", "comp": "acompressor=threshold=-18dB:ratio=1.8:attack=25:release=220"},
    "custom": {"target_lufs": -14.0, "true_peak_db": -1.0, "eq": "", "comp": ""},
}


def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("FFmpeg is required for audio processing but was not found on PATH.")
    return exe


def probe_audio(path: Path) -> Dict[str, Any]:
    """Inspect real audio metadata (duration, sample_rate, channels, codec, loudness/peak)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    ffprobe = shutil.which("ffprobe")
    duration = 0.0
    sample_rate = 44100
    channels = 2
    codec = path.suffix.lstrip(".").lower()

    if ffprobe:
        cmd = [
            ffprobe, "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        if res.returncode == 0 and res.stdout.strip():
            info = json.loads(res.stdout)
            fmt = info.get("format", {})
            duration = float(fmt.get("duration") or 0.0)
            for s in info.get("streams", []):
                if s.get("codec_type") == "audio":
                    sample_rate = int(s.get("sample_rate") or 44100)
                    channels = int(s.get("channels") or 2)
                    codec = s.get("codec_name") or codec
                    if duration <= 0 and s.get("duration"):
                        duration = float(s["duration"])
                    break

    metrics = measure_loudness(path)
    return {
        "file_path": str(path),
        "file_size_bytes": path.stat().st_size,
        "duration_sec": round(duration, 3),
        "sample_rate": sample_rate,
        "channels": channels,
        "codec": codec,
        **metrics,
    }


def measure_loudness(path: Path) -> Dict[str, Any]:
    """Measure integrated LUFS and true peak using FFmpeg ebur128/loudnorm filter, with RMS fallback."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg, "-hide_banner", "-i", str(path),
            "-af", "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
            "-f", "null", "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        stderr = res.stderr or ""
        start = stderr.rfind("{")
        end = stderr.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(stderr[start : end + 1])
                in_i = float(data.get("input_i", -24.0))
                in_tp = float(data.get("input_tp", -3.0))
                in_lra = float(data.get("input_lra", 0.0))
                return {
                    "loudness_lufs": round(in_i, 2) if math.isfinite(in_i) else -70.0,
                    "true_peak_db": round(in_tp, 2) if math.isfinite(in_tp) else -70.0,
                    "loudness_range_lu": round(in_lra, 2) if math.isfinite(in_lra) else 0.0,
                    "clipping_detected": bool(math.isfinite(in_tp) and in_tp >= -0.1),
                }
            except Exception:
                pass

    # Fallback via scipy wavfile if WAV
    if path.suffix.lower() == ".wav":
        sr, data = wavfile.read(str(path))
        arr = data.astype(np.float64)
        if np.issubdtype(data.dtype, np.integer):
            arr = arr / float(np.iinfo(data.dtype).max)
        rms = float(np.sqrt(np.mean(arr**2)) + 1e-12)
        peak = float(np.max(np.abs(arr)) + 1e-12)
        return {
            "loudness_lufs": round(20.0 * math.log10(rms), 2),
            "true_peak_db": round(20.0 * math.log10(peak), 2),
            "loudness_range_lu": 0.0,
            "clipping_detected": peak >= 0.99,
        }
    return {"loudness_lufs": -24.0, "true_peak_db": -3.0, "loudness_range_lu": 0.0, "clipping_detected": False}


def export_audio_format(source_path: Path, output_format: str, output_dir: Optional[Path] = None, bitrate: str = "320k") -> Path:
    """Convert any audio file into real playable WAV, MP3, or FLAC without mutating the source."""
    ffmpeg = require_ffmpeg()
    fmt = output_format.lower().lstrip(".")
    if fmt not in {"wav", "mp3", "flac"}:
        raise ValueError(f"Unsupported export format '{fmt}'. Choose wav, mp3, or flac.")
    dest_dir = output_dir or source_path.parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / f"{sanitize_filename(source_path.stem)}_{new_id()}.{fmt}"

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path)]
    if fmt == "wav":
        cmd += ["-c:a", "pcm_s16le", "-ar", "44100"]
    elif fmt == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", bitrate, "-ar", "44100"]
    elif fmt == "flac":
        cmd += ["-c:a", "flac", "-compression_level", "5", "-ar", "44100"]
    cmd.append(str(out_path))

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if res.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"Audio export to {fmt} failed: {res.stderr}")
    return out_path


def preprocess_voice_sample(source_path: Path, output_dir: Path, sample_rate: int = 24000) -> Dict[str, Any]:
    """
    Preprocess an authorized voice sample for voice cloning:
    - Convert to mono WAV at target sample rate
    - Highpass rumble filter + gentle spectral denoise (afftdn)
    - Silence trimming (silenceremove)
    - Loudness normalization (-16 LUFS, TP -1.5 dB)
    - Preserves unmodified original recording
    """
    ffmpeg = require_ffmpeg()
    output_dir.mkdir(parents=True, exist_ok=True)
    processed_path = output_dir / f"processed_{sanitize_filename(source_path.stem)}.wav"

    af_chain = (
        "highpass=f=75,"
        "afftdn=nf=-25,"
        "silenceremove=start_periods=1:start_duration=0.2:start_threshold=-45dB:"
        "stop_periods=-1:stop_duration=0.4:stop_threshold=-45dB,"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source_path),
        "-ac", "1", "-ar", str(sample_rate),
        "-af", af_chain,
        "-c:a", "pcm_s16le",
        str(processed_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if res.returncode != 0 or not processed_path.exists():
        # Fallback without silenceremove if clip is very short
        cmd_fb = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(source_path),
            "-ac", "1", "-ar", str(sample_rate),
            "-af", "highpass=f=75,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "pcm_s16le",
            str(processed_path),
        ]
        res2 = subprocess.run(cmd_fb, capture_output=True, text=True, timeout=120, check=False)
        if res2.returncode != 0 or not processed_path.exists():
            raise RuntimeError(f"Voice preprocessing failed: {res2.stderr}")

    orig_info = probe_audio(source_path)
    proc_info = probe_audio(processed_path)
    quality_warnings: List[str] = []
    if proc_info["duration_sec"] < 3.0:
        quality_warnings.append("Processed clip is shorter than 3 seconds; 6-30 seconds of clean speech is recommended.")
    if orig_info["clipping_detected"]:
        quality_warnings.append("Clipping detected in original recording; re-recording with lower gain may improve cloning.")

    return {
        "original_info": orig_info,
        "processed_path": str(processed_path),
        "processed_info": proc_info,
        "quality_warnings": quality_warnings,
    }


def apply_audio_edits(source_path: Path, operations: Dict[str, Any], output_dir: Optional[Path] = None) -> Dict[str, Any]:
    """
    Apply non-destructive audio editing & mastering operations via FFmpeg filtergraph.
    Supports: trim_start, trim_end, fade_in, fade_out, remove_silence, volume_db,
    pitch_semitones, tempo, eq_low_db, eq_mid_db, eq_high_db, compress, limit,
    reverb, denoise, stereo_width, normalize_lufs, preset, output_format.
    """
    ffmpeg = require_ffmpeg()
    source_path = Path(source_path)
    if not source_path.exists():
        raise FileNotFoundError(f"Source audio not found: {source_path}")

    dest_dir = output_dir or (DIRS["outputs"] / "edited")
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_fmt = str(operations.get("output_format", "wav")).lower().lstrip(".")
    if out_fmt not in {"wav", "mp3", "flac"}:
        out_fmt = "wav"
    out_path = dest_dir / f"edited_{sanitize_filename(source_path.stem)}_{new_id()}.{out_fmt}"

    filters: List[str] = []
    trim_start = operations.get("trim_start")
    trim_end = operations.get("trim_end")
    if trim_start is not None or trim_end is not None:
        t_parts = []
        if trim_start is not None:
            t_parts.append(f"start={float(trim_start)}")
        if trim_end is not None:
            t_parts.append(f"end={float(trim_end)}")
        filters.append(f"atrim={':'.join(t_parts)},asetpts=PTS-STARTPTS")

    if operations.get("denoise"):
        filters.append("afftdn=nf=-25")

    if operations.get("remove_silence"):
        filters.append("silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:stop_duration=0.5:stop_threshold=-45dB")

    volume_db = float(operations.get("volume_db") or 0.0)
    if abs(volume_db) > 0.01:
        filters.append(f"volume={volume_db}dB")

    tempo = float(operations.get("tempo") or 1.0)
    if abs(tempo - 1.0) > 0.01:
        tempo = max(0.5, min(2.0, tempo))
        filters.append(f"atempo={tempo}")

    pitch_st = float(operations.get("pitch_semitones") or 0.0)
    if abs(pitch_st) > 0.01:
        factor = 2.0 ** (pitch_st / 12.0)
        filters.append(f"asetrate=44100*{factor:.5f},aresample=44100,atempo={1.0/factor:.5f}")

    eq_low = float(operations.get("eq_low_db") or 0.0)
    eq_mid = float(operations.get("eq_mid_db") or 0.0)
    eq_high = float(operations.get("eq_high_db") or 0.0)
    if abs(eq_low) > 0.01:
        filters.append(f"bass=g={eq_low}:f=100")
    if abs(eq_mid) > 0.01:
        filters.append(f"equalizer=f=1500:t=q:w=1.0:g={eq_mid}")
    if abs(eq_high) > 0.01:
        filters.append(f"treble=g={eq_high}:f=8000")

    if operations.get("reverb"):
        filters.append("aecho=0.8:0.88:55:0.25")

    stereo_width = operations.get("stereo_width")
    if stereo_width is not None and abs(float(stereo_width) - 1.0) > 0.01:
        w = max(0.0, min(2.0, float(stereo_width)))
        filters.append(f"extrastereo=m={w}")

    preset_name = str(operations.get("preset") or "").lower()
    preset = MASTERING_PRESETS.get(preset_name)
    if preset:
        if preset["eq"]:
            filters.append(preset["eq"])
        if preset["comp"]:
            filters.append(preset["comp"])

    if operations.get("compress") and not preset:
        filters.append("acompressor=threshold=-16dB:ratio=3:attack=10:release=120")

    fade_in = float(operations.get("fade_in") or 0.0)
    if fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={fade_in}")

    fade_out = float(operations.get("fade_out") or 0.0)
    if fade_out > 0:
        info = probe_audio(source_path)
        dur = float(trim_end or info["duration_sec"]) - float(trim_start or 0.0)
        st = max(0.0, dur - fade_out)
        filters.append(f"afade=t=out:st={st:.2f}:d={fade_out}")

    target_lufs = operations.get("normalize_lufs")
    if target_lufs is None and preset:
        target_lufs = preset["target_lufs"]
    true_peak = float(operations.get("true_peak_db") or (preset["true_peak_db"] if preset else -1.0))

    if target_lufs is not None:
        filters.append(f"loudnorm=I={float(target_lufs)}:TP={true_peak}:LRA=11")
    if operations.get("limit", True):
        limit_linear = 10.0 ** (true_peak / 20.0)
        filters.append(f"alimiter=limit={limit_linear:.4f}:attack=5:release=50")

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path)]
    if filters:
        cmd += ["-af", ",".join(filters)]
    if out_fmt == "wav":
        cmd += ["-c:a", "pcm_s16le", "-ar", "44100"]
    elif out_fmt == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "44100"]
    elif out_fmt == "flac":
        cmd += ["-c:a", "flac", "-ar", "44100"]
    cmd.append(str(out_path))

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240, check=False)
    if res.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"Audio processing failed: {res.stderr}")

    out_info = probe_audio(out_path)
    return {
        "source_audio_path": str(source_path),
        "output_audio_path": str(out_path),
        "preset": preset_name or "custom",
        "operations": operations,
        **out_info,
    }


def mix_vocals_and_instrumental(
    vocals_path: Path,
    instrumental_path: Path,
    output_path: Path,
    vocal_gain_db: float = 0.0,
    instrumental_gain_db: float = -1.5,
    mastering_preset: str = "music_streaming",
) -> Dict[str, Any]:
    """Mix separated/converted vocals with instrumental backing track and apply mastering."""
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_mix = output_path.parent / f"tmp_mix_{new_id()}.wav"

    fc = (
        f"[0:a]volume={vocal_gain_db}dB[v];"
        f"[1:a]volume={instrumental_gain_db}dB[i];"
        f"[v][i]amix=inputs=2:duration=longest:dropout_transition=2:normalize=0[m]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(vocals_path), "-i", str(instrumental_path),
        "-filter_complex", fc, "-map", "[m]",
        "-c:a", "pcm_s16le", "-ar", "44100",
        str(tmp_mix),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if res.returncode != 0 or not tmp_mix.exists():
        raise RuntimeError(f"Mixing vocals and instrumental failed: {res.stderr}")

    try:
        mastered = apply_audio_edits(tmp_mix, {"preset": mastering_preset, "limit": True}, output_dir=output_path.parent)
        shutil.move(mastered["output_audio_path"], output_path)
        mastered["output_audio_path"] = str(output_path)
        return mastered
    finally:
        tmp_mix.unlink(missing_ok=True)


def merge_audio_files(paths: List[Path], output_path: Path, crossfade_ms: int = 40) -> Dict[str, Any]:
    """Smoothly join multiple audio segments (e.g., long-form TTS chunks) with crossfade to prevent clicks."""
    ffmpeg = require_ffmpeg()
    if not paths:
        raise ValueError("No audio files provided to merge.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(paths) == 1:
        shutil.copy2(paths[0], output_path)
        return probe_audio(output_path)

    cf_sec = max(0.0, crossfade_ms / 1000.0)
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for p in paths:
        cmd += ["-i", str(p)]

    if cf_sec > 0 and len(paths) <= 20:
        fc_parts = []
        prev = "[0:a]"
        for idx in range(1, len(paths)):
            out_lbl = f"[a{idx}]" if idx < len(paths) - 1 else "[aout]"
            fc_parts.append(f"{prev}[{idx}:a]acrossfade=d={cf_sec:.3f}:c1=tri:c2=tri{out_lbl}")
            prev = out_lbl
        cmd += ["-filter_complex", ";".join(fc_parts), "-map", "[aout]"]
    else:
        concat_in = "".join(f"[{i}:a]" for i in range(len(paths)))
        cmd += ["-filter_complex", f"{concat_in}concat=n={len(paths)}:v=0:a=1[aout]", "-map", "[aout]"]

    cmd += ["-c:a", "pcm_s16le", "-ar", "44100", str(output_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240, check=False)
    if res.returncode != 0 or not output_path.exists():
        raise RuntimeError(f"Merging audio segments failed: {res.stderr}")
    return probe_audio(output_path)
