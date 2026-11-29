"""Management API routes: Projects, Voice Library, Datasets, Training, Job Queue + SSE, Models, Downloads, Settings, System Monitor."""

from __future__ import annotations

import asyncio
import json
import queue
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from backend.config import DIRS, PROJECT_ROOT, load_model_registry, load_settings, safe_resolve_path, sanitize_filename, save_settings
from backend.database.db import db, new_id, utc_now
from backend.schemas.models import (
    BatchJobsRequest,
    DatasetCreateRequest,
    DownloadEnqueueRequest,
    ProjectCreate,
    ProjectUpdate,
    SettingsUpdateRequest,
    TrainingCreateRequest,
    VoiceProfileUpdate,
)
from backend.services.dataset_service import dataset_service
from backend.services.training_service import TRAINING_CAPABILITIES, training_service
from backend.services.voice_library import voice_library_service
from download_manager.manager import download_manager
from engines.ace_step.adapter import ace_step_engine
from engines.chatterbox.adapter import chatterbox_engine
from engines.demucs.adapter import demucs_engine
from engines.heartmula.adapter import heartmula_engine
from engines.ollama.adapter import ollama_engine
from engines.rvc.adapter import rvc_engine
from engines.whisper.adapter import whisper_engine
from engines.yue.adapter import audiocraft_engine, f5_tts_engine, openvoice_engine, yue_engine
from job_queue.queue import job_queue
from resource_manager.manager import resource_manager

router = APIRouter(prefix="/api", tags=["management"])

ALL_ENGINES = [
    ace_step_engine, heartmula_engine, yue_engine,
    chatterbox_engine, openvoice_engine, f5_tts_engine,
    rvc_engine, demucs_engine, whisper_engine, ollama_engine, audiocraft_engine,
]


# --- System Monitor & Diagnostics ---
@router.get("/system/hardware")
def get_hardware() -> Dict[str, Any]:
    return {
        "hardware": resource_manager.snapshot().to_dict(),
        "adaptive_defaults": resource_manager.get_adaptive_defaults(),
        "storage": download_manager.get_storage_usage(),
    }


@router.get("/system/logs")
def get_logs(lines: int = 120) -> Dict[str, Any]:
    log_files = sorted(DIRS["logs"].glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    items = []
    for lf in log_files[:10]:
        content = lf.read_text(encoding="utf-8", errors="replace").splitlines()
        items.append({"filename": lf.name, "tail": content[-lines:]})
    return {"logs": items}


# --- Settings ---
@router.get("/settings")
def get_settings_api() -> Dict[str, Any]:
    s = load_settings()
    if s.get("huggingface_token"):
        s["huggingface_token_set"] = True
        s["huggingface_token"] = "***"
    return s


@router.put("/settings")
def update_settings_api(req: SettingsUpdateRequest) -> Dict[str, Any]:
    return save_settings(req.updates)


# --- Projects ---
@router.get("/projects")
def list_projects(search: str = "", include_archived: bool = False) -> Dict[str, Any]:
    q = "SELECT * FROM projects WHERE 1=1"
    params: List[Any] = []
    if not include_archived:
        q += " AND archived = 0"
    if search.strip():
        q += " AND (name LIKE ? OR description LIKE ?)"
        pat = f"%{search.strip()}%"
        params.extend([pat, pat])
    q += " ORDER BY updated_at DESC"
    return {"projects": db.fetch_all(q, tuple(params))}


@router.post("/projects")
def create_project(req: ProjectCreate) -> Dict[str, Any]:
    pid = new_id("proj")
    now = utc_now()
    db.execute(
        "INSERT INTO projects (id, name, description, project_type, status, archived, metadata_json, created_at, updated_at) VALUES (?, ?, ?, ?, 'active', 0, '{}', ?, ?)",
        (pid, req.name.strip(), req.description.strip(), req.project_type, now, now),
    )
    return db.fetch_one("SELECT * FROM projects WHERE id = ?", (pid,)) or {"id": pid}


@router.patch("/projects/{project_id}")
def update_project(project_id: str, req: ProjectUpdate) -> Dict[str, Any]:
    sets, params = [], []
    if req.name is not None:
        sets.append("name = ?")
        params.append(req.name.strip())
    if req.description is not None:
        sets.append("description = ?")
        params.append(req.description.strip())
    if req.status is not None:
        sets.append("status = ?")
        params.append(req.status)
    if req.archived is not None:
        sets.append("archived = ?")
        params.append(1 if req.archived else 0)
    if sets:
        sets.append("updated_at = ?")
        params.append(utc_now())
        params.append(project_id)
        db.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", tuple(params))
    row = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Project not found.")
    return row


@router.post("/projects/{project_id}/duplicate")
def duplicate_project(project_id: str) -> Dict[str, Any]:
    orig = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not orig:
        raise HTTPException(status_code=404, detail="Project not found.")
    pid = new_id("proj")
    now = utc_now()
    db.execute(
        "INSERT INTO projects (id, name, description, project_type, status, archived, metadata_json, created_at, updated_at) VALUES (?, ?, ?, ?, 'active', 0, ?, ?, ?)",
        (pid, f"{orig['name']} (Copy)", orig["description"], orig["project_type"], orig["metadata_json"], now, now),
    )
    return db.fetch_one("SELECT * FROM projects WHERE id = ?", (pid,)) or {"id": pid}


@router.delete("/projects/{project_id}")
def delete_project(project_id: str) -> Dict[str, Any]:
    deleted = db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    if not deleted:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"deleted": True, "id": project_id}


@router.post("/database/backup")
def backup_database() -> Dict[str, Any]:
    path = db.backup()
    return {"backup_path": str(path), "filename": path.name}


# --- Voice Library ---
@router.get("/voices")
def list_voices(voice_type: Optional[str] = None, search: str = "") -> Dict[str, Any]:
    return {"voices": voice_library_service.list_profiles(voice_type=voice_type, search=search)}


@router.post("/voices")
async def create_voice_profile(
    file: UploadFile = File(...),
    name: str = Form(...),
    voice_type: str = Form("both"),
    preferred_language: str = Form("hi"),
    description: str = Form(""),
    authorization_confirmed: bool = Form(False),
    authorization_note: str = Form(""),
    pitch_shift: int = Form(0),
    f0_method: str = Form("rmvpe"),
) -> Dict[str, Any]:
    if not authorization_confirmed:
        raise HTTPException(status_code=400, detail="You must confirm voice ownership or permission.")
    tmp_dir = DIRS["outputs"] / "uploads" / "voices_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"{new_id('v')}_{sanitize_filename(file.filename or 'voice.wav')}"
    with open(tmp_path, "wb") as fh:
        fh.write(await file.read())
    try:
        return voice_library_service.create_profile(
            name=name,
            original_audio_path=tmp_path,
            voice_type=voice_type,
            preferred_language=preferred_language,
            description=description,
            authorization_confirmed=authorization_confirmed,
            authorization_note=authorization_note,
            pitch_shift=pitch_shift,
            f0_method=f0_method,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)


@router.get("/voices/{voice_id}")
def get_voice(voice_id: str) -> Dict[str, Any]:
    prof = voice_library_service.get_profile(voice_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Voice profile not found.")
    return prof


@router.patch("/voices/{voice_id}")
def update_voice(voice_id: str, req: VoiceProfileUpdate) -> Dict[str, Any]:
    try:
        return voice_library_service.update_profile(voice_id, {k: v for k, v in req.dict().items() if v is not None})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/voices/{voice_id}/duplicate")
def duplicate_voice(voice_id: str) -> Dict[str, Any]:
    try:
        return voice_library_service.duplicate_profile(voice_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/voices/{voice_id}/export")
def export_voice(voice_id: str) -> FileResponse:
    try:
        zpath = voice_library_service.export_profile_zip(voice_id)
        return FileResponse(str(zpath), filename=zpath.name, media_type="application/zip")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/voices/import")
async def import_voice(file: UploadFile = File(...)) -> Dict[str, Any]:
    tmp = DIRS["outputs"] / f"{new_id('imp')}_{sanitize_filename(file.filename or 'profile.zip')}"
    tmp.write_bytes(await file.read())
    try:
        return voice_library_service.import_profile_zip(tmp)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)


@router.delete("/voices/{voice_id}")
def delete_voice(voice_id: str) -> Dict[str, Any]:
    if not voice_library_service.delete_profile(voice_id):
        raise HTTPException(status_code=404, detail="Voice profile not found.")
    return {"deleted": True, "id": voice_id}


# --- Datasets ---
@router.get("/datasets")
def list_datasets() -> Dict[str, Any]:
    return {"datasets": dataset_service.list_datasets()}


@router.post("/datasets")
def create_dataset(req: DatasetCreateRequest) -> Dict[str, Any]:
    return dataset_service.create_dataset(req.name, req.category, req.license, req.provenance)


@router.post("/datasets/{dataset_id}/analyze")
def analyze_dataset(dataset_id: str) -> Dict[str, Any]:
    try:
        return dataset_service.analyze_dataset(dataset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/split")
def split_dataset(dataset_id: str, train_ratio: float = 0.8, val_ratio: float = 0.1) -> Dict[str, Any]:
    try:
        return {"splits": dataset_service.split_dataset(dataset_id, train_ratio=train_ratio, val_ratio=val_ratio)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str) -> Dict[str, Any]:
    return {"deleted": dataset_service.delete_dataset(dataset_id)}


# --- Training Studio ---
@router.get("/training/capabilities")
def get_training_capabilities() -> Dict[str, Any]:
    return {"capabilities": TRAINING_CAPABILITIES}


@router.get("/training/sessions")
def list_training_sessions() -> Dict[str, Any]:
    return {"sessions": training_service.list_sessions()}


@router.post("/training/sessions")
def create_training_session(req: TrainingCreateRequest) -> Dict[str, Any]:
    try:
        return training_service.create_session(req.name, req.category, req.dataset_id, req.config, req.voice_profile_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/training/sessions/{session_id}/start")
def start_training_session(session_id: str) -> Dict[str, Any]:
    try:
        return training_service.start_session(session_id)
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/training/sessions/{session_id}/stop")
def stop_training_session(session_id: str) -> Dict[str, Any]:
    return {"stopped": training_service.stop_session(session_id)}


# --- Bulk Job Queue & SSE ---
@router.get("/jobs")
def list_jobs(status: Optional[str] = None) -> Dict[str, Any]:
    return {"paused": job_queue.is_paused(), "jobs": job_queue.list_jobs(status=status)}


@router.post("/jobs/batch")
def enqueue_batch_jobs(req: BatchJobsRequest) -> Dict[str, Any]:
    created = job_queue.enqueue_batch(req.jobs)
    return {"count": len(created), "jobs": created}


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> Dict[str, Any]:
    j = job_queue.get_job(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="Job not found.")
    return j


@router.post("/jobs/queue/pause")
def pause_queue() -> Dict[str, Any]:
    job_queue.pause_queue()
    return {"paused": True}


@router.post("/jobs/queue/resume")
def resume_queue() -> Dict[str, Any]:
    job_queue.resume_queue()
    return {"paused": False}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> Dict[str, Any]:
    return {"cancelled": job_queue.cancel_job(job_id)}


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str) -> Dict[str, Any]:
    return {"retried": job_queue.retry_job(job_id)}


@router.post("/jobs/{job_id}/skip")
def skip_job(job_id: str) -> Dict[str, Any]:
    return {"skipped": job_queue.skip_job(job_id)}


@router.post("/jobs/{job_id}/duplicate")
def duplicate_job(job_id: str) -> Dict[str, Any]:
    dup = job_queue.duplicate_job(job_id)
    if not dup:
        raise HTTPException(status_code=404, detail="Job not found.")
    return dup


@router.post("/jobs/{job_id}/priority/{priority}")
def set_job_priority(job_id: str, priority: int) -> Dict[str, Any]:
    return {"updated": job_queue.set_priority(job_id, priority)}


@router.get("/jobs/export/zip")
def export_jobs_zip() -> FileResponse:
    zpath = job_queue.export_completed_zip()
    return FileResponse(str(zpath), filename=zpath.name, media_type="application/zip")


@router.get("/events/stream")
async def sse_events() -> StreamingResponse:
    sub = job_queue.subscribe()

    async def event_gen():
        try:
            yield f"data: {json.dumps({'type': 'connected'})}\n\n"
            while True:
                try:
                    evt = sub.get_nowait()
                    yield f"data: {json.dumps(evt)}\n\n"
                except queue.Empty:
                    await asyncio.sleep(0.5)
        finally:
            job_queue.unsubscribe(sub)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


# --- Models & Download Manager ---
@router.get("/models")
def list_models() -> Dict[str, Any]:
    reg = load_model_registry()
    statuses = {e.model_id: e.status().to_dict() for e in ALL_ENGINES}
    db_rows = {r["id"]: r for r in db.fetch_all("SELECT * FROM models")}
    merged = []
    for m in reg.get("models", []):
        st = statuses.get(m["id"], {})
        dbr = db_rows.get(m["id"], {})
        merged.append({**m, "runtime_status": st, "install_status": dbr.get("install_status", "not_installed"), "verification_status": dbr.get("verification_status", "unverified")})
    return {"install_modes": reg.get("install_modes", {}), "models": merged}


@router.delete("/models/{model_id}")
def delete_model(model_id: str) -> Dict[str, Any]:
    try:
        return download_manager.delete_model_files(model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/downloads")
def list_downloads() -> Dict[str, Any]:
    return {"downloads": download_manager.list_downloads(), "storage": download_manager.get_storage_usage()}


@router.post("/downloads")
def enqueue_download(req: DownloadEnqueueRequest) -> Dict[str, Any]:
    try:
        target = DIRS["models"] / sanitize_filename(req.model_id) / sanitize_filename(req.target_filename)
        return download_manager.enqueue_file_download(req.model_id, req.source_url, target, req.expected_sha256)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/downloads/{download_id}/pause")
def pause_download(download_id: str) -> Dict[str, Any]:
    return {"paused": download_manager.pause_download(download_id)}


@router.post("/downloads/{download_id}/resume")
def resume_download(download_id: str) -> Dict[str, Any]:
    return {"resumed": download_manager.resume_download(download_id)}


@router.post("/downloads/{download_id}/cancel")
def cancel_download(download_id: str) -> Dict[str, Any]:
    return {"cancelled": download_manager.cancel_download(download_id)}
