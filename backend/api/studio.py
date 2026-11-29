"""Studio API routes: Songs, Lyrics, Voiceover, Covers, Dubbing, Audio Separation, Editing, Mastering, Lyrics Video."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from backend.config import (
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_VIDEO_EXTENSIONS,
    DIRS,
    PROJECT_ROOT,
    load_settings,
    safe_resolve_path,
    sanitize_filename,
)
from backend.database.db import db, new_id, utc_now
from backend.schemas.models import (
    AudioEditRequest,
    AudioExportRequest,
    CoverSongRequest,
    DubbingRequest,
    LyricsGenerateRequest,
    LyricsVideoRequest,
    SeparateRequest,
    SongGenerateRequest,
    TranslateRequest,
    VoiceoverRequest,
)
from backend.services.video_generator import generate_lyrics_video
from engines.base import CommercialLicenseError, EngineNotInstalledError
from engines.mastering.engine import MASTERING_PRESETS, apply_audio_edits, export_audio_format, probe_audio
from engines.ollama.adapter import ollama_engine
from job_queue.queue import job_queue

router = APIRouter(prefix="/api", tags=["studio"])


@router.post("/upload")
async def upload_media(file: UploadFile = File(...), category: str = "general") -> Dict[str, Any]:
    settings = load_settings()
    max_bytes = int(settings.get("max_upload_mb", 500)) * 1024 * 1024
    safe_name = sanitize_filename(file.filename or "upload.wav")
    ext = Path(safe_name).suffix.lower()
    allowed = ALLOWED_AUDIO_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS | ALLOWED_IMAGE_EXTENSIONS
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported file extension '{ext}'.")

    dest_dir = DIRS["outputs"] / "uploads" / sanitize_filename(category, "general")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{new_id('up')}_{safe_name}"

    written = 0
    with open(dest_path, "wb") as out_f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                out_f.close()
                dest_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"File exceeds {settings.get('max_upload_mb', 500)} MB limit.")
            out_f.write(chunk)

    info: Dict[str, Any] = {"file_path": str(dest_path), "filename": dest_path.name, "size_bytes": written}
    if ext in ALLOWED_AUDIO_EXTENSIONS:
        try:
            info["audio_info"] = probe_audio(dest_path)
        except Exception:
            pass
    return info


@router.get("/files/stream")
def stream_file(path: str) -> FileResponse:
    try:
        resolved = safe_resolve_path(PROJECT_ROOT, path)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(str(resolved), filename=resolved.name)


@router.post("/lyrics/generate")
def generate_lyrics(req: LyricsGenerateRequest) -> Dict[str, Any]:
    try:
        return ollama_engine.generate_lyrics(
            topic=req.topic,
            language=req.language,
            genre=req.genre,
            mood=req.mood,
            sections=req.sections,
            model=req.model,
        )
    except EngineNotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/lyrics/translate")
def translate_lyrics(req: TranslateRequest) -> Dict[str, Any]:
    try:
        translated = ollama_engine.translate_text(req.text, req.source_language, req.target_language, model=req.model)
        return {"translated_text": translated, "target_language": req.target_language}
    except EngineNotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/songs/generate")
def generate_song(req: SongGenerateRequest) -> Dict[str, Any]:
    style = req.style_prompt or f"{req.genre}, {req.mood}, {req.vocal_type} vocals, {req.instruments}".strip(", ")
    if req.mode == "simple" and req.prompt:
        style = f"{req.prompt}. {style}".strip(". ")
    payload = req.dict()
    payload["style_prompt"] = style

    job = job_queue.enqueue(
        job_type="song_generation",
        payload=payload,
        project_id=req.project_id,
        project_name=req.title,
        mode=req.mode,
        voice_profile_id=req.voice_profile_id,
        language=req.language,
        genre=req.genre,
        duration_sec=req.duration_sec,
        seed=req.seed,
        model_id=req.model_id,
        requires_gpu=True,
    )
    return {"status": "queued", "job": job}


@router.get("/songs")
def list_songs() -> Dict[str, Any]:
    rows = db.fetch_all("SELECT * FROM songs ORDER BY created_at DESC LIMIT 200")
    return {"songs": rows}


@router.post("/voiceover/generate")
def generate_voiceover(req: VoiceoverRequest) -> Dict[str, Any]:
    job = job_queue.enqueue(
        job_type="voiceover_generation",
        payload=req.dict(),
        project_name=req.title,
        voice_profile_id=req.voice_profile_id,
        language=req.language,
        model_id=req.engine_id,
        requires_gpu=req.variant != "nano",
    )
    return {"status": "queued", "job": job}


@router.post("/separate")
def separate_audio(req: SeparateRequest) -> Dict[str, Any]:
    job = job_queue.enqueue(
        job_type="audio_separation",
        payload=req.dict(),
        project_name=Path(req.input_audio_path).stem,
        model_id="demucs_htdemucs",
        requires_gpu=True,
    )
    return {"status": "queued", "job": job}


@router.post("/covers/generate")
def generate_cover(req: CoverSongRequest) -> Dict[str, Any]:
    job = job_queue.enqueue(
        job_type="cover_song",
        payload=req.dict(),
        project_name=f"Cover_{Path(req.input_audio_path).stem}",
        voice_profile_id=req.voice_profile_id,
        model_id="rvc_v2",
        requires_gpu=True,
    )
    return {"status": "queued", "job": job}


@router.post("/dubbing/generate")
def generate_dubbing(req: DubbingRequest) -> Dict[str, Any]:
    job = job_queue.enqueue(
        job_type="ai_dubbing",
        payload=req.dict(),
        project_name=f"Dub_{Path(req.input_media_path).stem}",
        voice_profile_id=req.voice_profile_id,
        language=req.target_language,
        model_id="chatterbox_multilingual",
        requires_gpu=True,
    )
    return {"status": "queued", "job": job}


@router.get("/audio/presets")
def get_mastering_presets() -> Dict[str, Any]:
    return {"presets": MASTERING_PRESETS}


@router.post("/audio/edit")
def edit_audio(req: AudioEditRequest) -> Dict[str, Any]:
    try:
        src = safe_resolve_path(PROJECT_ROOT, req.source_audio_path)
        res = apply_audio_edits(src, req.operations)
        db.execute(
            """
            INSERT INTO audio_edits (id, source_audio_path, output_audio_path, operations_json, preset, loudness_lufs, true_peak_db, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("edit"),
                str(src),
                res["output_audio_path"],
                json.dumps(req.operations),
                res["preset"],
                res.get("loudness_lufs"),
                res.get("true_peak_db"),
                utc_now(),
            ),
        )
        return res
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/audio/export")
def export_audio(req: AudioExportRequest) -> Dict[str, Any]:
    try:
        src = safe_resolve_path(PROJECT_ROOT, req.source_audio_path)
        out = export_audio_format(src, req.output_format, bitrate=req.bitrate)
        return {"output_path": str(out), "format": req.output_format, **probe_audio(out)}
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/video/lyrics")
def create_lyrics_video(req: LyricsVideoRequest) -> Dict[str, Any]:
    try:
        audio_p = safe_resolve_path(PROJECT_ROOT, req.audio_path)
        bg_p = safe_resolve_path(PROJECT_ROOT, req.background_path) if req.background_path else None
        return generate_lyrics_video(
            audio_path=audio_p,
            lyrics=req.lyrics,
            title=req.title,
            artist=req.artist,
            watermark=req.watermark,
            aspect_ratio=req.aspect_ratio,
            resolution=req.resolution,
            background_path=bg_p,
            bg_color=req.bg_color,
            text_color=req.text_color,
            highlight_color=req.highlight_color,
            waveform_color=req.waveform_color,
            font_name=req.font_name,
            show_waveform=req.show_waveform,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
