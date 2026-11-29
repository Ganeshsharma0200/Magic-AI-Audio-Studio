"""Automatic Lyrics Video Generator using FFmpeg (9:16, 16:9, 1:1; 720p/1080p/4K; animated ASS lyrics + waveform)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from engines.mastering.engine import probe_audio, require_ffmpeg

ASPECT_RESOLUTIONS: Dict[Tuple[str, str], Tuple[int, int]] = {
    ("16:9", "720p"): (1280, 720),
    ("16:9", "1080p"): (1920, 1080),
    ("16:9", "4k"): (3840, 2160),
    ("9:16", "720p"): (720, 1280),
    ("9:16", "1080p"): (1080, 1920),
    ("9:16", "4k"): (2160, 3840),
    ("1:1", "720p"): (720, 720),
    ("1:1", "1080p"): (1080, 1080),
    ("1:1", "4k"): (2160, 2160),
}


def _ass_time(sec: float) -> str:
    cs_total = max(0, int(round(sec * 100)))
    h, rem = divmod(cs_total, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha: str = "00") -> str:
    c = hex_color.strip().lstrip("#")
    if len(c) != 6:
        c = "FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha}{b}{g}{r}".upper()


def _build_ass_subtitles(
    lyrics_lines: List[str],
    duration_sec: float,
    width: int,
    height: int,
    title: str,
    artist: str,
    watermark: str,
    font_name: str,
    text_color: str,
    highlight_color: str,
) -> str:
    """Create ASS subtitle file with karaoke word-highlighting, title header, and optional watermark."""
    primary = _hex_to_ass_bgr(highlight_color)
    secondary = _hex_to_ass_bgr(text_color)
    font_size = max(32, int(height * 0.052))
    title_size = max(28, int(height * 0.042))
    wm_size = max(18, int(height * 0.022))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyric,{font_name},{font_size},{primary},{secondary},&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,2,5,60,60,60,1
Style: Header,{font_name},{title_size},{secondary},{secondary},&H00000000,&H64000000,1,0,0,0,100,100,1,0,1,2,1,8,40,40,48,1
Style: Watermark,{font_name},{wm_size},&H60FFFFFF,&H60FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,3,30,30,24,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: List[str] = []
    if title or artist:
        label = f"{title} — {artist}".strip(" —")
        events.append(f"Dialogue: 1,0:00:00.00,{_ass_time(duration_sec)},Header,,0,0,0,,{label}")
    if watermark:
        events.append(f"Dialogue: 1,0:00:00.00,{_ass_time(duration_sec)},Watermark,,0,0,0,,{watermark}")

    clean_lines = [ln.strip() for ln in lyrics_lines if ln.strip() and not ln.strip().startswith("[")]
    if clean_lines and duration_sec > 0:
        slot = duration_sec / len(clean_lines)
        for idx, line in enumerate(clean_lines):
            st = idx * slot
            en = min(duration_sec, (idx + 1) * slot)
            words = line.split()
            if words:
                dur_cs = max(10, int((en - st) * 100 / len(words)))
                karaoke = " ".join(f"{{\\kf{dur_cs}}}{w}" for w in words)
            else:
                karaoke = line
            events.append(f"Dialogue: 0,{_ass_time(st)},{_ass_time(en)},Lyric,,0,0,0,,{{\\fad(180,180)}}{karaoke}")

    return header + "\n".join(events) + "\n"


def _has_nvenc(ffmpeg: str) -> bool:
    if not shutil.which("nvidia-smi"):
        return False
    res = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=10, check=False)
    return "h264_nvenc" in (res.stdout or "")


def generate_lyrics_video(
    audio_path: Path,
    lyrics: str,
    title: str = "Magic AI Audio Studio",
    artist: str = "",
    watermark: str = "",
    aspect_ratio: str = "16:9",
    resolution: str = "1080p",
    background_path: Optional[Path] = None,
    bg_color: str = "#0F172A",
    text_color: str = "#F8FAFC",
    highlight_color: str = "#38BDF8",
    waveform_color: str = "#38BDF8",
    font_name: str = "DejaVu Sans",
    show_waveform: bool = True,
) -> Dict[str, Any]:
    """Generate a real playable MP4 lyrics video with synchronized audio, animated lyrics, and waveform."""
    ffmpeg = require_ffmpeg()
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    info = probe_audio(audio_path)
    duration = max(1.0, float(info["duration_sec"]))

    ar = aspect_ratio if aspect_ratio in {"16:9", "9:16", "1:1"} else "16:9"
    res_key = resolution.lower() if resolution.lower() in {"720p", "1080p", "4k"} else "1080p"
    width, height = ASPECT_RESOLUTIONS[(ar, res_key)]

    DIRS["videos"].mkdir(parents=True, exist_ok=True)
    vid_id = new_id("vid")
    out_mp4 = DIRS["videos"] / f"{sanitize_filename(title)}_{vid_id}.mp4"
    ass_path = DIRS["videos"] / f"{vid_id}.ass"

    ass_text = _build_ass_subtitles(
        lyrics_lines=lyrics.splitlines(),
        duration_sec=duration,
        width=width,
        height=height,
        title=title,
        artist=artist,
        watermark=watermark,
        font_name=font_name,
        text_color=text_color,
        highlight_color=highlight_color,
    )
    ass_path.write_text(ass_text, encoding="utf-8")

    # Use relative filename with cwd=ass_path.parent so Windows drive colons, spaces, and '=' never break FFmpeg ass filter
    ass_escaped = ass_path.name
    wave_h = max(80, int(height * 0.14))
    wave_color_clean = waveform_color.strip().lstrip("#") or "38BDF8"
    bg_hex = bg_color.strip().lstrip("#") or "0F172A"

    cmd: List[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if background_path and Path(background_path).exists():
        bg_p = Path(background_path)
        if bg_p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            cmd += ["-loop", "1", "-i", str(bg_p)]
        else:
            cmd += ["-stream_loop", "-1", "-i", str(bg_p)]
    else:
        cmd += ["-f", "lavfi", "-i", f"color=c=0x{bg_hex}:s={width}x{height}:r=30:d={duration:.2f}"]

    cmd += ["-i", str(audio_path)]

    bg_scale = f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1[bg]"
    if show_waveform:
        fc = (
            f"{bg_scale};"
            f"[1:a]showwaves=s={width}x{wave_h}:mode=cline:rate=30:colors=0x{wave_color_clean}[waves];"
            f"[bg][waves]overlay=0:{height - wave_h - 24}[withwave];"
            f"[withwave]ass='{ass_escaped}'[vout]"
        )
    else:
        fc = f"{bg_scale};[bg]ass='{ass_escaped}'[vout]"

    vcodec = "h264_nvenc" if _has_nvenc(ffmpeg) else "libx264"
    cmd += [
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "1:a:0",
        "-c:v", vcodec, "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "192k",
        "-t", f"{duration:.2f}",
        "-movflags", "+faststart",
        str(out_mp4),
    ]

    res = subprocess.run(cmd, cwd=str(ass_path.parent), capture_output=True, text=True, timeout=600, check=False)
    if res.returncode != 0 and vcodec == "h264_nvenc":
        # Retry with software libx264 if NVENC fails
        cmd[cmd.index("h264_nvenc")] = "libx264"
        res = subprocess.run(cmd, cwd=str(ass_path.parent), capture_output=True, text=True, timeout=600, check=False)

    ass_path.unlink(missing_ok=True)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"Lyrics video generation failed: {res.stderr}")

    return {
        "output_path": str(out_mp4),
        "width": width,
        "height": height,
        "aspect_ratio": ar,
        "resolution": res_key,
        "duration_sec": round(duration, 2),
        "file_size_bytes": out_mp4.stat().st_size,
        "video_codec": vcodec,
    }
