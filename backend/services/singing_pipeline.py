"""9-step Singing Voice Conversion pipeline & AI Dubbing pipeline orchestrators."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.services.voice_library import voice_library_service
from engines.ace_step.adapter import ace_step_engine
from engines.base import ProgressFn
from engines.chatterbox.adapter import chatterbox_engine
from engines.demucs.adapter import demucs_engine
from engines.mastering.engine import mix_vocals_and_instrumental, require_ffmpeg
from engines.ollama.adapter import ollama_engine
from engines.rvc.adapter import rvc_engine
from engines.whisper.adapter import whisper_engine


def run_song_with_custom_voice_pipeline(
    style_prompt: str,
    lyrics: str,
    title: str,
    voice_profile_id: Optional[str] = None,
    duration_sec: float = 90.0,
    bpm: Optional[int] = None,
    musical_key: str = "",
    language: str = "hi",
    seed: Optional[int] = None,
    infer_steps: int = 8,
    guidance_scale: float = 7.0,
    instrumental_only: bool = False,
    mastering_preset: str = "music_streaming",
    on_progress: Optional[ProgressFn] = None,
) -> Dict[str, Any]:
    """
    Executes the full 9-step Singing Conversion Pipeline when a trained singing voice profile is selected:
    1. Generate complete song using ACE-Step 1.5
    2. Separate vocals and instrumental using Demucs
    3. Extract pitch (RMVPE inside RVC)
    4. Load selected trained RVC checkpoint & feature index
    5. Convert singing vocals
    6-7. Align & mix converted vocals with instrumental
    8. Apply audio mastering
    9. Export complete song + individual stems
    """
    if on_progress:
        on_progress("song_generation", 10.0, "Step 1: Generating song with ACE-Step 1.5...")

    song_res = ace_step_engine.generate_song(
        style_prompt=style_prompt,
        lyrics=lyrics,
        title=title,
        duration_sec=duration_sec,
        bpm=bpm,
        musical_key=musical_key,
        language=language,
        seed=seed,
        infer_steps=infer_steps,
        guidance_scale=guidance_scale,
        instrumental_only=instrumental_only,
        on_progress=on_progress,
    )
    base_audio = Path(song_res["output_path"])

    if instrumental_only or not voice_profile_id:
        return {
            "output_path": str(base_audio),
            "base_song_path": str(base_audio),
            "stems": {},
            "voice_converted": False,
            "model_id": song_res.get("model_id", "ace_step_1_5"),
        }

    profile = voice_library_service.get_profile(voice_profile_id)
    if not profile:
        raise KeyError(f"Voice profile '{voice_profile_id}' not found.")
    if not profile.get("has_singing_checkpoint"):
        raise RuntimeError(
            f"Voice profile '{profile['name']}' does not yet have a trained RVC singing checkpoint (.pth). "
            "Train a singing voice model in Model Training Studio or attach a .pth checkpoint to this voice profile."
        )

    if on_progress:
        on_progress("stem_separation", 45.0, "Step 2: Separating vocals and instrumental with Demucs...")
    sep = demucs_engine.separate(str(base_audio), model_variant="htdemucs", two_stems="vocals", on_progress=on_progress)

    if on_progress:
        on_progress("voice_conversion", 65.0, f"Steps 3-5: Converting vocals to '{profile['name']}' via RVC...")
    conv = rvc_engine.convert_voice(
        input_audio_path=sep["vocals_path"],
        checkpoint_path=profile["checkpoint_path"],
        feature_index_path=profile.get("feature_index_path", ""),
        pitch_shift=int(profile.get("pitch_shift", 0)),
        f0_method=profile.get("f0_method", "rmvpe"),
        index_rate=float(profile.get("generation_settings", {}).get("index_rate", 0.75)),
        on_progress=on_progress,
    )

    if on_progress:
        on_progress("mixing_and_mastering", 85.0, "Steps 6-9: Mixing converted vocals + instrumental and mastering...")
    final_path = DIRS["songs"] / f"{sanitize_filename(title)}_voiced_{new_id()}.wav"
    mastered = mix_vocals_and_instrumental(
        vocals_path=Path(conv["output_path"]),
        instrumental_path=Path(sep["instrumental_path"]),
        output_path=final_path,
        mastering_preset=mastering_preset,
    )

    if on_progress:
        on_progress("completed", 100.0, "Custom-voice song pipeline completed.")

    return {
        "output_path": str(final_path),
        "base_song_path": str(base_audio),
        "stems": {
            "original_vocals": sep["vocals_path"],
            "converted_vocals": conv["output_path"],
            "instrumental": sep["instrumental_path"],
        },
        "voice_converted": True,
        "voice_profile_id": voice_profile_id,
        "loudness_lufs": mastered.get("loudness_lufs"),
        "duration_sec": mastered.get("duration_sec"),
    }


def run_ai_dubbing_pipeline(
    input_media_path: Path,
    target_language: str,
    voice_profile_id: str,
    preserve_background: bool = True,
    generate_srt: bool = True,
    on_progress: Optional[ProgressFn] = None,
) -> Dict[str, Any]:
    """
    Authorized audio/video dubbing pipeline:
    1. Extract audio from media
    2. Optional Demucs separation to preserve background music/ambience
    3. Transcribe speech & detect original language via Faster-Whisper
    4. Translate text via Ollama local LLM
    5. Synthesize translated speech using saved voice profile (Chatterbox)
    6. Mix dubbed speech with background audio & mux back into video if input was video
    """
    ffmpeg = require_ffmpeg()
    inp = Path(input_media_path)
    if not inp.exists():
        raise FileNotFoundError(f"Media file not found: {inp}")

    profile = voice_library_service.get_profile(voice_profile_id)
    if not profile:
        raise KeyError(f"Voice profile '{voice_profile_id}' not found.")

    run_dir = DIRS["dubbed_audio"] / f"dub_{sanitize_filename(inp.stem)}_{new_id()}"
    run_dir.mkdir(parents=True, exist_ok=True)
    extracted_wav = run_dir / "extracted_source.wav"

    if on_progress:
        on_progress("extract_audio", 10.0, "Extracting audio track via FFmpeg...")
    res = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(inp), "-vn", "-ac", "2", "-ar", "44100", str(extracted_wav)],
        capture_output=True, text=True, timeout=180, check=False,
    )
    if res.returncode != 0 or not extracted_wav.exists():
        raise RuntimeError(f"Audio extraction failed: {res.stderr}")

    bg_path: Optional[Path] = None
    speech_source = extracted_wav
    if preserve_background and demucs_engine.is_venv_ready():
        if on_progress:
            on_progress("separate_background", 25.0, "Separating speech from background audio...")
        sep = demucs_engine.separate(str(extracted_wav), two_stems="vocals")
        speech_source = Path(sep["vocals_path"])
        bg_path = Path(sep["instrumental_path"])

    if on_progress:
        on_progress("transcribe", 40.0, "Transcribing source speech with Faster-Whisper...")
    tr = whisper_engine.transcribe(str(speech_source), export_srt=generate_srt)
    src_lang = tr.get("language", "auto")
    src_text = tr.get("text", "")

    if on_progress:
        on_progress("translate", 55.0, f"Translating from {src_lang} to {target_language} via Ollama...")
    translated_text = ollama_engine.translate_text(src_text, src_lang, target_language)

    if on_progress:
        on_progress("synthesize", 75.0, f"Synthesizing dubbed speech using voice '{profile['name']}'...")
    ref_audio = profile["processed_audio_path"] or profile["original_audio_path"]
    dub_speech = chatterbox_engine.synthesize_speech(
        text=translated_text,
        reference_audio_path=ref_audio,
        language=target_language[:2].lower(),
        title=f"dub_{inp.stem}",
    )

    final_audio = run_dir / f"{sanitize_filename(inp.stem)}_dubbed_{target_language}.wav"
    if bg_path and bg_path.exists():
        if on_progress:
            on_progress("mix", 90.0, "Mixing dubbed speech with preserved background audio...")
        mix_vocals_and_instrumental(Path(dub_speech["output_path"]), bg_path, final_audio, mastering_preset="youtube")
    else:
        shutil.copy2(dub_speech["output_path"], final_audio)

    final_output = final_audio
    if inp.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi"}:
        final_video = run_dir / f"{sanitize_filename(inp.stem)}_dubbed_{target_language}.mp4"
        mux_res = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(inp), "-i", str(final_audio),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                str(final_video),
            ],
            capture_output=True, text=True, timeout=240, check=False,
        )
        if mux_res.returncode == 0 and final_video.exists():
            final_output = final_video

    if on_progress:
        on_progress("completed", 100.0, "AI dubbing pipeline completed.")
    return {
        "output_path": str(final_output),
        "dubbed_audio_path": str(final_audio),
        "source_language": src_lang,
        "target_language": target_language,
        "source_text": src_text,
        "translated_text": translated_text,
        "srt_path": tr.get("srt_path", ""),
    }
