"""Centralized configuration, path security, and settings management for Magic AI Audio Studio."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(os.environ.get("MAGIC_AUDIO_ROOT", Path(__file__).resolve().parent.parent)).resolve()
CONFIG_DIR = PROJECT_ROOT / "config"
DEFAULT_SETTINGS_PATH = CONFIG_DIR / "settings.default.json"
USER_SETTINGS_PATH = CONFIG_DIR / "settings.json"
MODEL_REGISTRY_PATH = PROJECT_ROOT / "model_registry.json"
DB_PATH = Path(os.environ.get("MAGIC_AUDIO_DB", PROJECT_ROOT / "projects" / "magic_audio_studio.db")).resolve()

DIRS = {
    "datasets": PROJECT_ROOT / "datasets",
    "models": PROJECT_ROOT / "models",
    "repositories": PROJECT_ROOT / "repositories",
    "model_cache": PROJECT_ROOT / "model_cache",
    "environments": PROJECT_ROOT / "environments",
    "voice_library": PROJECT_ROOT / "voice_library",
    "projects": PROJECT_ROOT / "projects",
    "outputs": PROJECT_ROOT / "outputs",
    "songs": PROJECT_ROOT / "outputs" / "songs",
    "voiceovers": PROJECT_ROOT / "outputs" / "voiceovers",
    "instrumentals": PROJECT_ROOT / "outputs" / "instrumentals",
    "stems": PROJECT_ROOT / "outputs" / "stems",
    "dubbed_audio": PROJECT_ROOT / "outputs" / "dubbed_audio",
    "videos": PROJECT_ROOT / "outputs" / "videos",
    "logs": PROJECT_ROOT / "logs",
    "backups": PROJECT_ROOT / "projects" / "backups",
}

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aac"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_SCRIPT_EXTENSIONS = {".txt", ".csv", ".json", ".srt", ".docx"}

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def ensure_directories() -> None:
    for path in DIRS.values():
        path.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def sanitize_filename(filename: str, fallback: str = "file") -> str:
    """Sanitize untrusted filenames to prevent path traversal and shell metacharacters."""
    base = Path(filename or fallback).name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = fallback
    return cleaned[:160]


def safe_resolve_path(base_dir: Path, relative_or_abs: str | Path) -> Path:
    """Resolve a path and strictly enforce that it resides within base_dir."""
    base_resolved = base_dir.resolve()
    candidate = Path(relative_or_abs)
    if not candidate.is_absolute():
        candidate = base_resolved / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError(f"Path '{resolved}' escapes allowed base directory '{base_resolved}'") from exc
    return resolved


def atomic_write_json(path: Path, data: Any) -> None:
    """Atomically write JSON via temp file + os.replace to prevent corruption on crash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def load_settings() -> Dict[str, Any]:
    ensure_directories()
    defaults: Dict[str, Any] = {}
    if DEFAULT_SETTINGS_PATH.exists():
        defaults = json.loads(DEFAULT_SETTINGS_PATH.read_text(encoding="utf-8"))
    if USER_SETTINGS_PATH.exists():
        user_cfg = json.loads(USER_SETTINGS_PATH.read_text(encoding="utf-8"))
        defaults.update(user_cfg)
    return defaults


def save_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    current = load_settings()
    current.update(updates)
    atomic_write_json(USER_SETTINGS_PATH, current)
    return current


def load_model_registry() -> Dict[str, Any]:
    if not MODEL_REGISTRY_PATH.exists():
        return {"schema_version": "1.0.0", "models": [], "install_modes": {}}
    return json.loads(MODEL_REGISTRY_PATH.read_text(encoding="utf-8"))
