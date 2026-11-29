"""Persistent SQLite job queue with crash recovery, single-GPU scheduling, and SSE progress events."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.config import DIRS
from backend.database.db import Database, db, new_id, utc_now

logger = logging.getLogger("magic_audio.job_queue")

JobHandler = Callable[[Dict[str, Any], Callable[[str, float, str], None]], Dict[str, Any]]


class PersistentJobQueue:
    """
    SQLite-backed batch generation job queue.
    - Persists all jobs and job_events across crashes and restarts.
    - Runs 1 heavy GPU job at a time by default, and up to N lightweight CPU jobs concurrently.
    - Supports start, pause, resume, cancel, retry, skip, priority update, duplicate, and ZIP export.
    """

    def __init__(self, database: Optional[Database] = None, cpu_workers: int = 2) -> None:
        self.db = database or db
        self._handlers: Dict[str, JobHandler] = {}
        self._paused = threading.Event()
        self._stop = threading.Event()
        self._gpu_thread: Optional[threading.Thread] = None
        self._cpu_threads: List[threading.Thread] = []
        self._cpu_workers = max(1, cpu_workers)
        self._subscribers: List[queue.Queue] = []
        self._sub_lock = threading.Lock()
        self._claim_lock = threading.Lock()

    def register_handler(self, job_type: str, handler: JobHandler) -> None:
        self._handlers[job_type] = handler

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._sub_lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._sub_lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast(self, event: Dict[str, Any]) -> None:
        with self._sub_lock:
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.remove(q)

    def log_event(self, job_id: str, event_type: str, stage: str, progress_pct: float, message: str = "") -> None:
        now = utc_now()
        self.db.execute(
            "INSERT INTO job_events (job_id, event_type, stage, progress_pct, message, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, event_type, stage, progress_pct, message, now),
        )
        self.db.execute(
            "UPDATE generation_jobs SET stage = ?, progress_pct = ?, updated_at = ? WHERE id = ?",
            (stage, progress_pct, now, job_id),
        )
        self._broadcast(
            {
                "job_id": job_id,
                "event_type": event_type,
                "stage": stage,
                "progress_pct": progress_pct,
                "message": message,
                "timestamp": now,
            }
        )

    def recover_interrupted_jobs(self) -> int:
        """Reset any jobs left in 'running' state after a crash/restart back to 'queued'."""
        rows = self.db.fetch_all("SELECT id FROM generation_jobs WHERE status = 'running'")
        now = utc_now()
        for r in rows:
            self.db.execute(
                "UPDATE generation_jobs SET status = 'queued', stage = 'recovered_after_restart', updated_at = ? WHERE id = ?",
                (now, r["id"]),
            )
            self.log_event(r["id"], "recovered", "recovered_after_restart", 0.0, "Re-queued after application restart.")
        return len(rows)

    def enqueue(
        self,
        job_type: str,
        payload: Dict[str, Any],
        project_id: Optional[str] = None,
        project_name: str = "",
        mode: str = "simple",
        voice_profile_id: Optional[str] = None,
        language: str = "en",
        genre: str = "",
        duration_sec: float = 0.0,
        seed: Optional[int] = None,
        model_id: str = "",
        priority: int = 5,
        requires_gpu: bool = True,
    ) -> Dict[str, Any]:
        job_id = new_id("job")
        now = utc_now()
        self.db.execute(
            """
            INSERT INTO generation_jobs (
                id, project_id, project_name, job_type, mode, payload_json, voice_profile_id,
                language, genre, duration_sec, seed, model_id, output_path, priority,
                status, stage, progress_pct, retry_count, max_retries, requires_gpu,
                error_message, result_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, 'queued', 'queued', 0.0, 0, 2, ?, '', '{}', ?, ?)
            """,
            (
                job_id,
                project_id,
                project_name,
                job_type,
                mode,
                json.dumps(payload, ensure_ascii=False),
                voice_profile_id,
                language,
                genre,
                duration_sec,
                seed,
                model_id,
                priority,
                1 if requires_gpu else 0,
                now,
                now,
            ),
        )
        self.log_event(job_id, "queued", "queued", 0.0, f"Queued {job_type} job.")
        return self.get_job(job_id) or {"id": job_id}

    def enqueue_batch(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        created = []
        for item in items:
            created.append(
                self.enqueue(
                    job_type=item.get("job_type", "song_generation"),
                    payload=item.get("payload", item),
                    project_id=item.get("project_id"),
                    project_name=item.get("project_name", ""),
                    mode=item.get("mode", "simple"),
                    voice_profile_id=item.get("voice_profile_id"),
                    language=item.get("language", "en"),
                    genre=item.get("genre", ""),
                    duration_sec=float(item.get("duration_sec", 0.0) or 0.0),
                    seed=item.get("seed"),
                    model_id=item.get("model_id", ""),
                    priority=int(item.get("priority", 5)),
                    requires_gpu=bool(item.get("requires_gpu", True)),
                )
            )
        return created

    def list_jobs(self, status: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
        if status:
            rows = self.db.fetch_all(
                "SELECT * FROM generation_jobs WHERE status = ? ORDER BY priority DESC, created_at DESC LIMIT ?",
                (status, limit),
            )
        else:
            rows = self.db.fetch_all(
                "SELECT * FROM generation_jobs ORDER BY priority DESC, created_at DESC LIMIT ?",
                (limit,),
            )
        for r in rows:
            r["payload"] = json.loads(r.get("payload_json") or "{}")
            r["result"] = json.loads(r.get("result_json") or "{}")
        return rows

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        r = self.db.fetch_one("SELECT * FROM generation_jobs WHERE id = ?", (job_id,))
        if not r:
            return None
        r["payload"] = json.loads(r.get("payload_json") or "{}")
        r["result"] = json.loads(r.get("result_json") or "{}")
        r["events"] = self.db.fetch_all("SELECT * FROM job_events WHERE job_id = ? ORDER BY id ASC", (job_id,))
        return r

    def pause_queue(self) -> None:
        self._paused.set()

    def resume_queue(self) -> None:
        self._paused.clear()

    def is_paused(self) -> bool:
        return self._paused.is_set()

    def cancel_job(self, job_id: str) -> bool:
        self.db.execute(
            "UPDATE generation_jobs SET status = 'cancelled', stage = 'cancelled', updated_at = ? WHERE id = ? AND status IN ('queued', 'paused', 'running')",
            (utc_now(), job_id),
        )
        self.log_event(job_id, "cancelled", "cancelled", 0.0, "Job cancelled by user.")
        return True

    def skip_job(self, job_id: str) -> bool:
        self.db.execute(
            "UPDATE generation_jobs SET status = 'skipped', stage = 'skipped', updated_at = ? WHERE id = ? AND status = 'queued'",
            (utc_now(), job_id),
        )
        self.log_event(job_id, "skipped", "skipped", 0.0, "Job skipped by user.")
        return True

    def retry_job(self, job_id: str) -> bool:
        self.db.execute(
            "UPDATE generation_jobs SET status = 'queued', stage = 'queued', progress_pct = 0.0, error_message = '', retry_count = retry_count + 1, updated_at = ? WHERE id = ?",
            (utc_now(), job_id),
        )
        self.log_event(job_id, "retried", "queued", 0.0, "Job manually re-queued.")
        return True

    def set_priority(self, job_id: str, priority: int) -> bool:
        self.db.execute(
            "UPDATE generation_jobs SET priority = ?, updated_at = ? WHERE id = ?",
            (max(1, min(10, int(priority))), utc_now(), job_id),
        )
        return True

    def duplicate_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        orig = self.get_job(job_id)
        if not orig:
            return None
        return self.enqueue(
            job_type=orig["job_type"],
            payload=orig["payload"],
            project_id=orig.get("project_id"),
            project_name=f"{orig.get('project_name', '')} (Copy)".strip(),
            mode=orig.get("mode", "simple"),
            voice_profile_id=orig.get("voice_profile_id"),
            language=orig.get("language", "en"),
            genre=orig.get("genre", ""),
            duration_sec=float(orig.get("duration_sec") or 0.0),
            seed=orig.get("seed"),
            model_id=orig.get("model_id", ""),
            priority=int(orig.get("priority") or 5),
            requires_gpu=bool(orig.get("requires_gpu")),
        )

    def export_completed_zip(self, job_ids: Optional[List[str]] = None) -> Path:
        if job_ids:
            placeholders = ",".join("?" for _ in job_ids)
            rows = self.db.fetch_all(
                f"SELECT * FROM generation_jobs WHERE id IN ({placeholders}) AND status = 'completed'",
                tuple(job_ids),
            )
        else:
            rows = self.db.fetch_all("SELECT * FROM generation_jobs WHERE status = 'completed'")

        zip_path = DIRS["outputs"] / f"batch_export_{new_id()}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            manifest = []
            for r in rows:
                out_path = r.get("output_path")
                if out_path and Path(out_path).exists():
                    arcname = f"{r['id']}_{Path(out_path).name}"
                    zf.write(out_path, arcname=arcname)
                    manifest.append({"job_id": r["id"], "job_type": r["job_type"], "file": arcname})
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        return zip_path

    def start_workers(self) -> None:
        self._stop.clear()
        self.recover_interrupted_jobs()
        if not self._gpu_thread or not self._gpu_thread.is_alive():
            self._gpu_thread = threading.Thread(target=self._worker_loop, args=(True,), daemon=True, name="gpu-job-worker")
            self._gpu_thread.start()
        if not any(t.is_alive() for t in self._cpu_threads):
            self._cpu_threads = []
            for idx in range(self._cpu_workers):
                t = threading.Thread(target=self._worker_loop, args=(False,), daemon=True, name=f"cpu-job-worker-{idx}")
                t.start()
                self._cpu_threads.append(t)

    def stop_workers(self) -> None:
        self._stop.set()

    def _claim_next_job(self, gpu_worker: bool) -> Optional[Dict[str, Any]]:
        with self._claim_lock:
            row = self.db.fetch_one(
                """
                SELECT * FROM generation_jobs
                WHERE status = 'queued' AND requires_gpu = ?
                ORDER BY priority DESC, created_at ASC
                LIMIT 1
                """,
                (1 if gpu_worker else 0,),
            )
            if not row:
                return None
            now = utc_now()
            self.db.execute(
                "UPDATE generation_jobs SET status = 'running', stage = 'starting', started_at = ?, updated_at = ? WHERE id = ?",
                (now, now, row["id"]),
            )
            row["payload"] = json.loads(row.get("payload_json") or "{}")
            return row

    def process_one(self, gpu_worker: bool) -> bool:
        """Process at most one queued job synchronously (useful for deterministic testing)."""
        if self._paused.is_set():
            return False
        job = self._claim_next_job(gpu_worker)
        if not job:
            return False
        self._execute_job(job)
        return True

    def _execute_job(self, job: Dict[str, Any]) -> None:
        job_id = job["id"]
        job_type = job["job_type"]
        handler = self._handlers.get(job_type)
        if not handler:
            msg = f"No registered handler for job_type '{job_type}'"
            self.db.execute(
                "UPDATE generation_jobs SET status = 'failed', stage = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (msg, utc_now(), job_id),
            )
            self.log_event(job_id, "failed", "failed", 0.0, msg)
            return

        def progress_cb(stage: str, pct: float, message: str = "") -> None:
            self.log_event(job_id, "progress", stage, pct, message)

        try:
            progress_cb("running", 5.0, f"Executing {job_type}")
            result = handler(job, progress_cb)
            output_path = str(result.get("output_path") or "")
            now = utc_now()
            self.db.execute(
                """
                UPDATE generation_jobs
                SET status = 'completed', stage = 'completed', progress_pct = 100.0,
                    output_path = ?, result_json = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (output_path, json.dumps(result, ensure_ascii=False), now, now, job_id),
            )
            self.log_event(job_id, "completed", "completed", 100.0, f"Completed: {output_path}")
        except Exception as exc:
            logger.exception("Job %s failed", job_id)
            now = utc_now()
            self.db.execute(
                """
                UPDATE generation_jobs
                SET status = 'failed', stage = 'failed', error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (str(exc), now, job_id),
            )
            self.log_event(job_id, "failed", "failed", 0.0, str(exc))

    def _worker_loop(self, gpu_worker: bool) -> None:
        while not self._stop.is_set():
            if self._paused.is_set():
                time.sleep(0.5)
                continue
            ran = self.process_one(gpu_worker)
            if not ran:
                time.sleep(0.5)


job_queue = PersistentJobQueue()
