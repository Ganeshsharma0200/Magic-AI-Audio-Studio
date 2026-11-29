"""SQLite database layer with versioned migrations, WAL mode, backup, and restore."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from backend.config import DB_PATH, DIRS, ensure_directories

_DB_LOCK = threading.RLock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


MIGRATIONS: List[tuple[int, str, str]] = [
    (
        1,
        "initial_schema",
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            project_type TEXT DEFAULT 'song',
            status TEXT DEFAULT 'active',
            archived INTEGER DEFAULT 0,
            metadata_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS songs (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            title TEXT NOT NULL,
            lyrics TEXT DEFAULT '',
            style_prompt TEXT DEFAULT '',
            genre TEXT DEFAULT '',
            mood TEXT DEFAULT '',
            language TEXT DEFAULT 'en',
            vocal_type TEXT DEFAULT 'auto',
            voice_profile_id TEXT,
            duration_sec REAL DEFAULT 0,
            bpm INTEGER,
            musical_key TEXT DEFAULT '',
            seed INTEGER,
            model_id TEXT DEFAULT 'ace_step_1_5',
            audio_path TEXT DEFAULT '',
            stems_json TEXT DEFAULT '{}',
            params_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS generated_audio (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            file_path TEXT NOT NULL,
            format TEXT DEFAULT 'wav',
            duration_sec REAL DEFAULT 0,
            sample_rate INTEGER DEFAULT 44100,
            channels INTEGER DEFAULT 2,
            file_size_bytes INTEGER DEFAULT 0,
            model_id TEXT DEFAULT '',
            voice_profile_id TEXT,
            metadata_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS voice_profiles (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            voice_type TEXT DEFAULT 'both',
            preferred_language TEXT DEFAULT 'hi',
            original_audio_path TEXT NOT NULL,
            processed_audio_path TEXT DEFAULT '',
            embedding_path TEXT DEFAULT '',
            speech_model_id TEXT DEFAULT 'chatterbox_multilingual',
            singing_model_id TEXT DEFAULT 'rvc_v2',
            checkpoint_path TEXT DEFAULT '',
            feature_index_path TEXT DEFAULT '',
            pitch_shift INTEGER DEFAULT 0,
            f0_method TEXT DEFAULT 'rmvpe',
            generation_settings_json TEXT DEFAULT '{}',
            compatibility_json TEXT DEFAULT '{}',
            quality_report_json TEXT DEFAULT '{}',
            authorization_confirmed INTEGER NOT NULL DEFAULT 0,
            authorization_note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS models (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            official_repo TEXT NOT NULL,
            model_identifier TEXT NOT NULL,
            license TEXT NOT NULL,
            weights_license TEXT NOT NULL,
            commercial_allowed INTEGER DEFAULT 1,
            install_status TEXT DEFAULT 'not_installed',
            verification_status TEXT DEFAULT 'unverified',
            local_path TEXT DEFAULT '',
            venv_name TEXT DEFAULT '',
            metadata_json TEXT DEFAULT '{}',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS model_versions (
            id TEXT PRIMARY KEY,
            model_id TEXT NOT NULL,
            version_tag TEXT NOT NULL,
            commit_hash TEXT DEFAULT '',
            checksum_sha256 TEXT DEFAULT '',
            is_active INTEGER DEFAULT 0,
            installed_at TEXT NOT NULL,
            FOREIGN KEY (model_id) REFERENCES models(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS model_downloads (
            id TEXT PRIMARY KEY,
            model_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            target_path TEXT NOT NULL,
            status TEXT DEFAULT 'queued',
            bytes_downloaded INTEGER DEFAULT 0,
            total_bytes INTEGER DEFAULT 0,
            progress_pct REAL DEFAULT 0.0,
            speed_bps REAL DEFAULT 0.0,
            eta_sec REAL DEFAULT 0.0,
            checksum_expected TEXT DEFAULT '',
            checksum_actual TEXT DEFAULT '',
            retry_count INTEGER DEFAULT 0,
            error_message TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS datasets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            directory_path TEXT NOT NULL,
            license TEXT DEFAULT 'User Authorized',
            provenance TEXT DEFAULT 'Local Upload',
            file_count INTEGER DEFAULT 0,
            total_duration_sec REAL DEFAULT 0.0,
            stats_json TEXT DEFAULT '{}',
            splits_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS training_sessions (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            model_id TEXT NOT NULL,
            dataset_id TEXT,
            voice_profile_id TEXT,
            status TEXT DEFAULT 'created',
            current_epoch INTEGER DEFAULT 0,
            total_epochs INTEGER DEFAULT 50,
            current_step INTEGER DEFAULT 0,
            train_loss REAL,
            val_loss REAL,
            learning_rate REAL,
            config_json TEXT DEFAULT '{}',
            metrics_history_json TEXT DEFAULT '[]',
            log_path TEXT DEFAULT '',
            error_message TEXT DEFAULT '',
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS training_checkpoints (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            epoch INTEGER NOT NULL,
            step INTEGER DEFAULT 0,
            checkpoint_path TEXT NOT NULL,
            index_path TEXT DEFAULT '',
            metrics_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES training_sessions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS generation_jobs (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            project_name TEXT DEFAULT '',
            job_type TEXT NOT NULL,
            mode TEXT DEFAULT 'simple',
            payload_json TEXT NOT NULL,
            voice_profile_id TEXT,
            language TEXT DEFAULT 'en',
            genre TEXT DEFAULT '',
            duration_sec REAL DEFAULT 0,
            seed INTEGER,
            model_id TEXT DEFAULT '',
            output_path TEXT DEFAULT '',
            priority INTEGER DEFAULT 5,
            status TEXT DEFAULT 'queued',
            stage TEXT DEFAULT 'queued',
            progress_pct REAL DEFAULT 0.0,
            retry_count INTEGER DEFAULT 0,
            max_retries INTEGER DEFAULT 2,
            requires_gpu INTEGER DEFAULT 1,
            error_message TEXT DEFAULT '',
            result_json TEXT DEFAULT '{}',
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS job_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            stage TEXT DEFAULT '',
            progress_pct REAL DEFAULT 0.0,
            message TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (job_id) REFERENCES generation_jobs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS audio_edits (
            id TEXT PRIMARY KEY,
            source_audio_path TEXT NOT NULL,
            output_audio_path TEXT NOT NULL,
            operations_json TEXT NOT NULL,
            preset TEXT DEFAULT 'custom',
            loudness_lufs REAL,
            true_peak_db REAL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_jobs_status_priority ON generation_jobs(status, priority DESC, created_at ASC);
        CREATE INDEX IF NOT EXISTS idx_job_events_job_id ON job_events(job_id);
        CREATE INDEX IF NOT EXISTS idx_songs_project_id ON songs(project_id);
        CREATE INDEX IF NOT EXISTS idx_audio_category ON generated_audio(category);
        """,
    )
]


class Database:
    """Thread-safe SQLite database wrapper with migrations and backup/restore."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        ensure_directories()
        self.db_path = Path(db_path or DB_PATH).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with _DB_LOCK:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def migrate(self) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                );
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied = {int(r["version"]) for r in rows}
            for version, name, sql in MIGRATIONS:
                if version not in applied:
                    conn.executescript(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, name, utc_now()),
                    )

    def fetch_all(self, query: str, params: tuple = ()) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def fetch_one(self, query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute(query, params).fetchone()
            return dict(row) if row else None

    def execute(self, query: str, params: tuple = ()) -> int:
        with self.connection() as conn:
            cur = conn.execute(query, params)
            return cur.rowcount

    def backup(self, destination: Optional[Path] = None) -> Path:
        DIRS["backups"].mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        dest = destination or (DIRS["backups"] / f"magic_audio_studio_{ts}.db")
        with self.connection() as src:
            dst = sqlite3.connect(str(dest))
            try:
                src.backup(dst)
            finally:
                dst.close()
        return dest

    def restore(self, backup_path: Path) -> None:
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup file not found: {backup_path}")
        with _DB_LOCK:
            shutil.copy2(backup_path, self.db_path)
            self.migrate()


db = Database()


def sync_registry_to_db(registry: Dict[str, Any], database: Optional[Database] = None) -> None:
    target_db = database or db
    now = utc_now()
    for m in registry.get("models", []):
        existing = target_db.fetch_one("SELECT install_status, verification_status, local_path FROM models WHERE id = ?", (m["id"],))
        install_status = existing["install_status"] if existing else "not_installed"
        verification_status = existing["verification_status"] if existing else "unverified"
        local_path = existing["local_path"] if existing else ""
        target_db.execute(
            """
            INSERT INTO models (
                id, name, category, official_repo, model_identifier, license, weights_license,
                commercial_allowed, install_status, verification_status, local_path, venv_name,
                metadata_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                category=excluded.category,
                official_repo=excluded.official_repo,
                model_identifier=excluded.model_identifier,
                license=excluded.license,
                weights_license=excluded.weights_license,
                commercial_allowed=excluded.commercial_allowed,
                venv_name=excluded.venv_name,
                metadata_json=excluded.metadata_json,
                updated_at=excluded.updated_at
            """,
            (
                m["id"],
                m["name"],
                m["category"],
                m["official_repo"],
                m["model_identifier"],
                m["license"],
                m["weights_license"],
                1 if m.get("commercial_allowed", True) else 0,
                install_status,
                verification_status,
                local_path,
                m.get("venv", ""),
                json.dumps(m),
                now,
            ),
        )
