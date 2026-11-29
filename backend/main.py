"""FastAPI entry point for Magic AI Audio Studio V1.0."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Ensure project root is on sys.path when invoked from any working directory
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.api.management import router as management_router
from backend.api.studio import router as studio_router
from backend.config import DIRS, ensure_directories, load_model_registry, load_settings
from backend.database.db import db, new_id, sync_registry_to_db, utc_now
from backend.services.singing_pipeline import run_ai_dubbing_pipeline, run_song_with_custom_voice_pipeline
from backend.services.voice_library import voice_library_service
from engines.chatterbox.adapter import chatterbox_engine
from engines.demucs.adapter import demucs_engine
from engines.mastering.engine import mix_vocals_and_instrumental, probe_audio
from engines.rvc.adapter import rvc_engine
from job_queue.queue import job_queue

ensure_directories()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(DIRS["logs"] / "backend.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("magic_audio.main")

app = FastAPI(
    title="Magic AI Audio Studio API",
    version="1.0.0",
    description="Local-first AI music generation, persistent voice cloning, singing voice conversion, dubbing, mastering, and lyrics video studio.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(studio_router)
app.include_router(management_router)


def _register_job_handlers() -> None:
    def handle_song(job: Dict[str, Any], progress: Callable[[str, float, str], None]) -> Dict[str, Any]:
        p = job["payload"]
        res = run_song_with_custom_voice_pipeline(
            style_prompt=p.get("style_prompt", ""),
            lyrics=p.get("lyrics", ""),
            title=p.get("title", "Untitled Song"),
            voice_profile_id=p.get("voice_profile_id"),
            duration_sec=float(p.get("duration_sec", 60.0)),
            bpm=p.get("bpm"),
            musical_key=p.get("musical_key", ""),
            language=p.get("language", "hi"),
            seed=p.get("seed"),
            infer_steps=int(p.get("infer_steps", 8)),
            guidance_scale=float(p.get("guidance_scale", 7.0)),
            instrumental_only=bool(p.get("instrumental_only", False)),
            on_progress=progress,
        )
        now = utc_now()
        db.execute(
            """
            INSERT INTO songs (
                id, project_id, title, lyrics, style_prompt, genre, mood, language,
                vocal_type, voice_profile_id, duration_sec, bpm, musical_key, seed,
                model_id, audio_path, stems_json, params_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("song"),
                p.get("project_id"),
                p.get("title", "Untitled Song"),
                p.get("lyrics", ""),
                p.get("style_prompt", ""),
                p.get("genre", ""),
                p.get("mood", ""),
                p.get("language", "hi"),
                p.get("vocal_type", "auto"),
                p.get("voice_profile_id"),
                float(res.get("duration_sec", p.get("duration_sec", 60.0))),
                p.get("bpm"),
                p.get("musical_key", ""),
                p.get("seed"),
                res.get("model_id", "ace_step_1_5"),
                res["output_path"],
                "{}",
                "{}",
                now,
                now,
            ),
        )
        return res

    def handle_voiceover(job: Dict[str, Any], progress: Callable[[str, float, str], None]) -> Dict[str, Any]:
        p = job["payload"]
        prof = voice_library_service.get_profile(p["voice_profile_id"])
        if not prof:
            raise KeyError(f"Voice profile '{p['voice_profile_id']}' not found.")
        ref = prof["processed_audio_path"] or prof["original_audio_path"]
        return chatterbox_engine.synthesize_speech(
            text=p["text"],
            reference_audio_path=ref,
            language=p.get("language", "hi"),
            exaggeration=float(p.get("exaggeration", 0.5)),
            cfg_weight=float(p.get("cfg_weight", 0.5)),
            speed=float(p.get("speed", 1.0)),
            pitch_semitones=float(p.get("pitch_semitones", 0.0)),
            variant=p.get("variant", "multilingual"),
            title=p.get("title", "voiceover"),
            on_progress=progress,
        )

    def handle_separate(job: Dict[str, Any], progress: Callable[[str, float, str], None]) -> Dict[str, Any]:
        p = job["payload"]
        res = demucs_engine.separate(
            input_audio_path=p["input_audio_path"],
            model_variant=p.get("model_variant", "htdemucs"),
            two_stems=p.get("two_stems"),
            output_format=p.get("output_format", "wav"),
            on_progress=progress,
        )
        res["output_path"] = res.get("vocals_path") or res.get("output_dir", "")
        return res

    def handle_cover(job: Dict[str, Any], progress: Callable[[str, float, str], None]) -> Dict[str, Any]:
        p = job["payload"]
        prof = voice_library_service.get_profile(p["voice_profile_id"])
        if not prof or not prof.get("has_singing_checkpoint"):
            raise RuntimeError("Selected voice profile does not have a trained RVC singing checkpoint (.pth).")
        sep = demucs_engine.separate(p["input_audio_path"], two_stems="vocals", on_progress=progress)
        conv = rvc_engine.convert_voice(
            input_audio_path=sep["vocals_path"],
            checkpoint_path=prof["checkpoint_path"],
            feature_index_path=prof.get("feature_index_path", ""),
            pitch_shift=int(p.get("pitch_shift", prof.get("pitch_shift", 0))),
            f0_method=p.get("f0_method", prof.get("f0_method", "rmvpe")),
            on_progress=progress,
        )
        out_path = DIRS["songs"] / f"cover_{new_id()}.wav"
        mix_vocals_and_instrumental(
            Path(conv["output_path"]),
            Path(sep["instrumental_path"]),
            out_path,
            mastering_preset=p.get("mastering_preset", "music_streaming"),
        )
        return {"output_path": str(out_path), "vocals_path": conv["output_path"], "instrumental_path": sep["instrumental_path"]}

    def handle_dubbing(job: Dict[str, Any], progress: Callable[[str, float, str], None]) -> Dict[str, Any]:
        p = job["payload"]
        return run_ai_dubbing_pipeline(
            input_media_path=Path(p["input_media_path"]),
            target_language=p.get("target_language", "Hindi"),
            voice_profile_id=p["voice_profile_id"],
            preserve_background=bool(p.get("preserve_background", True)),
            generate_srt=bool(p.get("generate_srt", True)),
            on_progress=progress,
        )

    job_queue.register_handler("song_generation", handle_song)
    job_queue.register_handler("voiceover_generation", handle_voiceover)
    job_queue.register_handler("audio_separation", handle_separate)
    job_queue.register_handler("cover_song", handle_cover)
    job_queue.register_handler("ai_dubbing", handle_dubbing)


@app.on_event("startup")
def on_startup() -> None:
    ensure_directories()
    sync_registry_to_db(load_model_registry(), db)
    _register_job_handlers()
    job_queue.start_workers()
    logger.info("Magic AI Audio Studio backend started.")


@app.on_event("shutdown")
def on_shutdown() -> None:
    job_queue.stop_workers()
    logger.info("Magic AI Audio Studio backend stopped.")


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "app": "Magic AI Audio Studio", "version": "1.0.0"}


# Serve built React frontend if present
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    cfg = load_settings()
    uvicorn.run(
        "backend.main:app",
        host=cfg.get("host", "127.0.0.1"),
        port=int(cfg.get("port", 8000)),
        reload=False,
    )
