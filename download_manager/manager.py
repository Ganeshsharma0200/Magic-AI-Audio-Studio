"""Resumable model download manager with HTTP Range resume, SHA-256 verification, and SQLite state."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

from backend.config import DIRS, load_model_registry, load_settings
from backend.database.db import Database, db, new_id, utc_now

logger = logging.getLogger("magic_audio.download_manager")

TRUSTED_DOMAINS = {
    "huggingface.co",
    "cdn-lfs.huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "myshell-public-repo-host.s3.amazonaws.com",
    "dl.fbaipublicfiles.com",
    "127.0.0.1",
    "localhost",
}


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class DownloadManager:
    """Manages resumable model downloads, pause/resume, retries, checksum verification, and storage."""

    def __init__(self, database: Optional[Database] = None) -> None:
        self.db = database or db
        self._pause_flags: Dict[str, threading.Event] = {}
        self._cancel_flags: Dict[str, threading.Event] = {}
        self._threads: Dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def _validate_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError(f"Unsupported download URL scheme: {parsed.scheme}")
        host = (parsed.hostname or "").lower()
        if host not in TRUSTED_DOMAINS and not host.endswith(".huggingface.co") and not host.endswith(".githubusercontent.com"):
            raise ValueError(f"Untrusted download host '{host}'. Only official model hosts are permitted.")

    def list_downloads(self) -> List[Dict[str, Any]]:
        return self.db.fetch_all("SELECT * FROM model_downloads ORDER BY created_at DESC")

    def get_download(self, download_id: str) -> Optional[Dict[str, Any]]:
        return self.db.fetch_one("SELECT * FROM model_downloads WHERE id = ?", (download_id,))

    def get_storage_usage(self) -> Dict[str, Any]:
        models_dir = Path(load_settings().get("model_directory", str(DIRS["models"]))).resolve()
        cache_dir = Path(load_settings().get("model_cache_directory", str(DIRS["model_cache"]))).resolve()

        def dir_size(p: Path) -> int:
            if not p.exists():
                return 0
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())

        models_bytes = dir_size(models_dir)
        cache_bytes = dir_size(cache_dir)
        disk = shutil.disk_usage(str(models_dir if models_dir.exists() else DIRS["models"]))
        return {
            "models_dir": str(models_dir),
            "cache_dir": str(cache_dir),
            "models_size_gb": round(models_bytes / (1024**3), 3),
            "cache_size_gb": round(cache_bytes / (1024**3), 3),
            "disk_free_gb": round(disk.free / (1024**3), 2),
        }

    def enqueue_file_download(
        self,
        model_id: str,
        source_url: str,
        target_path: Path,
        expected_sha256: str = "",
        start_async: bool = True,
    ) -> Dict[str, Any]:
        self._validate_url(source_url)
        target_path = Path(target_path).resolve()
        target_path.parent.mkdir(parents=True, exist_ok=True)

        # Duplicate download prevention: check if already downloaded and valid
        if target_path.exists():
            if not expected_sha256 or compute_sha256(target_path) == expected_sha256.lower():
                existing_done = self.db.fetch_one(
                    "SELECT * FROM model_downloads WHERE model_id = ? AND target_path = ? AND status = 'completed'",
                    (model_id, str(target_path)),
                )
                if existing_done:
                    return existing_done

        dl_id = new_id("dl")
        now = utc_now()
        self.db.execute(
            """
            INSERT INTO model_downloads (
                id, model_id, source_url, target_path, status, bytes_downloaded, total_bytes,
                progress_pct, speed_bps, eta_sec, checksum_expected, checksum_actual,
                retry_count, error_message, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'queued', 0, 0, 0.0, 0.0, 0.0, ?, '', 0, '', ?, ?)
            """,
            (dl_id, model_id, source_url, str(target_path), expected_sha256.lower(), now, now),
        )
        if start_async:
            self.start_download(dl_id)
        return self.get_download(dl_id) or {"id": dl_id}

    def start_download(self, download_id: str) -> None:
        with self._lock:
            self._pause_flags[download_id] = threading.Event()
            self._cancel_flags[download_id] = threading.Event()
            t = threading.Thread(target=self._run_download, args=(download_id,), daemon=True)
            self._threads[download_id] = t
            t.start()

    def run_download_sync(self, download_id: str) -> Dict[str, Any]:
        with self._lock:
            self._pause_flags[download_id] = threading.Event()
            self._cancel_flags[download_id] = threading.Event()
        self._run_download(download_id)
        return self.get_download(download_id) or {}

    def pause_download(self, download_id: str) -> bool:
        ev = self._pause_flags.get(download_id)
        if ev:
            ev.set()
        self.db.execute(
            "UPDATE model_downloads SET status = 'paused', updated_at = ? WHERE id = ? AND status IN ('queued', 'downloading')",
            (utc_now(), download_id),
        )
        return True

    def resume_download(self, download_id: str) -> bool:
        row = self.get_download(download_id)
        if not row:
            return False
        self.db.execute(
            "UPDATE model_downloads SET status = 'queued', error_message = '', updated_at = ? WHERE id = ?",
            (utc_now(), download_id),
        )
        self.start_download(download_id)
        return True

    def cancel_download(self, download_id: str) -> bool:
        ev = self._cancel_flags.get(download_id)
        if ev:
            ev.set()
        self.db.execute(
            "UPDATE model_downloads SET status = 'cancelled', updated_at = ? WHERE id = ?",
            (utc_now(), download_id),
        )
        return True

    def _run_download(self, download_id: str, max_retries: int = 3) -> None:
        row = self.get_download(download_id)
        if not row:
            return
        url = row["source_url"]
        target = Path(row["target_path"])
        part_file = Path(str(target) + ".part")
        expected_sha = (row.get("checksum_expected") or "").strip().lower()
        pause_ev = self._pause_flags.setdefault(download_id, threading.Event())
        cancel_ev = self._cancel_flags.setdefault(download_id, threading.Event())

        settings = load_settings()
        headers_base: Dict[str, str] = {"User-Agent": "Magic-AI-Audio-Studio/1.0"}
        hf_token = settings.get("huggingface_token") or os.environ.get("HF_TOKEN", "")
        if hf_token and "huggingface.co" in url:
            headers_base["Authorization"] = f"Bearer {hf_token}"

        attempt = int(row.get("retry_count") or 0)
        while attempt <= max_retries:
            if cancel_ev.is_set():
                return
            try:
                existing_bytes = part_file.stat().st_size if part_file.exists() else 0
                headers = dict(headers_base)
                if existing_bytes > 0:
                    headers["Range"] = f"bytes={existing_bytes}-"

                self.db.execute(
                    "UPDATE model_downloads SET status = 'downloading', retry_count = ?, error_message = '', updated_at = ? WHERE id = ?",
                    (attempt, utc_now(), download_id),
                )

                with requests.get(url, headers=headers, stream=True, timeout=30) as resp:
                    if resp.status_code == 416 and part_file.exists():
                        # Already complete in .part file
                        total_bytes = existing_bytes
                    elif resp.status_code in (200, 206):
                        if resp.status_code == 200 and existing_bytes > 0:
                            # Server did not honor Range; restart cleanly
                            existing_bytes = 0
                            mode = "wb"
                        else:
                            mode = "ab" if existing_bytes > 0 else "wb"

                        content_len = int(resp.headers.get("Content-Length", "0") or 0)
                        total_bytes = existing_bytes + content_len if resp.status_code == 206 else content_len
                        downloaded = existing_bytes
                        t_start = time.monotonic()
                        bytes_this_session = 0
                        last_db_update = t_start

                        with open(part_file, mode) as fh:
                            for chunk in resp.iter_content(chunk_size=262144):
                                if cancel_ev.is_set():
                                    return
                                if pause_ev.is_set():
                                    self.db.execute(
                                        """
                                        UPDATE model_downloads
                                        SET status = 'paused', bytes_downloaded = ?, total_bytes = ?,
                                            progress_pct = ?, updated_at = ?
                                        WHERE id = ?
                                        """,
                                        (
                                            downloaded,
                                            total_bytes,
                                            round((downloaded / total_bytes) * 100.0, 2) if total_bytes else 0.0,
                                            utc_now(),
                                            download_id,
                                        ),
                                    )
                                    return
                                if not chunk:
                                    continue
                                fh.write(chunk)
                                downloaded += len(chunk)
                                bytes_this_session += len(chunk)
                                now_m = time.monotonic()
                                if now_m - last_db_update >= 0.4:
                                    elapsed = max(0.001, now_m - t_start)
                                    speed = bytes_this_session / elapsed
                                    eta = ((total_bytes - downloaded) / speed) if (total_bytes and speed > 0) else 0.0
                                    pct = round((downloaded / total_bytes) * 100.0, 2) if total_bytes else 0.0
                                    self.db.execute(
                                        """
                                        UPDATE model_downloads
                                        SET bytes_downloaded = ?, total_bytes = ?, progress_pct = ?,
                                            speed_bps = ?, eta_sec = ?, updated_at = ?
                                        WHERE id = ?
                                        """,
                                        (downloaded, total_bytes, pct, round(speed, 1), round(eta, 1), utc_now(), download_id),
                                    )
                                    last_db_update = now_m
                    else:
                        raise RuntimeError(f"HTTP {resp.status_code} downloading {url}")

                actual_sha = compute_sha256(part_file)
                if expected_sha and actual_sha != expected_sha:
                    part_file.unlink(missing_ok=True)
                    raise ValueError(f"Checksum mismatch: expected {expected_sha}, got {actual_sha}")

                os.replace(part_file, target)
                final_size = target.stat().st_size
                self.db.execute(
                    """
                    UPDATE model_downloads
                    SET status = 'completed', bytes_downloaded = ?, total_bytes = ?,
                        progress_pct = 100.0, speed_bps = 0.0, eta_sec = 0.0,
                        checksum_actual = ?, error_message = '', updated_at = ?
                    WHERE id = ?
                    """,
                    (final_size, final_size, actual_sha, utc_now(), download_id),
                )
                self.db.execute(
                    "UPDATE models SET install_status = 'installed', verification_status = 'verified', local_path = ?, updated_at = ? WHERE id = ?",
                    (str(target.parent), utc_now(), row["model_id"]),
                )
                return
            except Exception as exc:
                attempt += 1
                logger.warning("Download %s attempt %d failed: %s", download_id, attempt, exc)
                if attempt > max_retries:
                    self.db.execute(
                        "UPDATE model_downloads SET status = 'failed', retry_count = ?, error_message = ?, updated_at = ? WHERE id = ?",
                        (attempt - 1, str(exc), utc_now(), download_id),
                    )
                    return
                time.sleep(min(2.0 * attempt, 5.0))

    def delete_model_files(self, model_id: str) -> Dict[str, Any]:
        model = self.db.fetch_one("SELECT * FROM models WHERE id = ?", (model_id,))
        if not model:
            raise ValueError(f"Model '{model_id}' not found")
        local_path = model.get("local_path")
        removed = False
        if local_path:
            p = Path(local_path)
            if p.exists() and str(DIRS["models"].resolve()) in str(p.resolve()):
                shutil.rmtree(p, ignore_errors=True)
                removed = True
        self.db.execute(
            "UPDATE models SET install_status = 'not_installed', verification_status = 'unverified', local_path = '', updated_at = ? WHERE id = ?",
            (utc_now(), model_id),
        )
        return {"model_id": model_id, "removed": removed}

    def get_model_manifest(self, model_id: str) -> Optional[Dict[str, Any]]:
        reg = load_model_registry()
        for m in reg.get("models", []):
            if m["id"] == model_id:
                return m
        return None


download_manager = DownloadManager()
