"""Dataset Manager service: scanning, audio quality checks, duplicate detection, splitting, and metadata export."""

from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import ALLOWED_AUDIO_EXTENSIONS, DIRS, sanitize_filename
from backend.database.db import Database, db, new_id, utc_now
from engines.mastering.engine import probe_audio


class DatasetService:
    def __init__(self, database: Optional[Database] = None) -> None:
        self.db = database or db

    def create_dataset(
        self,
        name: str,
        category: str = "singing_voice",
        license_name: str = "User Authorized",
        provenance: str = "Local Upload",
    ) -> Dict[str, Any]:
        ds_id = new_id("ds")
        ds_dir = DIRS["datasets"] / f"{sanitize_filename(name)}_{ds_id}"
        ds_dir.mkdir(parents=True, exist_ok=True)
        now = utc_now()
        self.db.execute(
            """
            INSERT INTO datasets (
                id, name, category, directory_path, license, provenance,
                file_count, total_duration_sec, stats_json, splits_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 0.0, '{}', '{}', ?, ?)
            """,
            (ds_id, name.strip(), category, str(ds_dir), license_name, provenance, now, now),
        )
        return self.get_dataset(ds_id) or {"id": ds_id}

    def list_datasets(self) -> List[Dict[str, Any]]:
        rows = self.db.fetch_all("SELECT * FROM datasets ORDER BY created_at DESC")
        return [self._hydrate(r) for r in rows]

    def get_dataset(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        r = self.db.fetch_one("SELECT * FROM datasets WHERE id = ?", (dataset_id,))
        return self._hydrate(r) if r else None

    def add_files(self, dataset_id: str, file_paths: List[Path]) -> Dict[str, Any]:
        ds = self.get_dataset(dataset_id)
        if not ds:
            raise KeyError(f"Dataset '{dataset_id}' not found.")
        ds_dir = Path(ds["directory_path"])
        ds_dir.mkdir(parents=True, exist_ok=True)
        for p in file_paths:
            if p.exists() and p.suffix.lower() in ALLOWED_AUDIO_EXTENSIONS:
                shutil.copy2(p, ds_dir / sanitize_filename(p.name))
        return self.analyze_dataset(dataset_id)

    def analyze_dataset(self, dataset_id: str) -> Dict[str, Any]:
        """Scan dataset directory: duration, sample rate, SHA-256 duplicates, corruption, silence, clipping."""
        ds = self.get_dataset(dataset_id)
        if not ds:
            raise KeyError(f"Dataset '{dataset_id}' not found.")
        ds_dir = Path(ds["directory_path"])
        audio_files = sorted(f for f in ds_dir.rglob("*") if f.is_file() and f.suffix.lower() in ALLOWED_AUDIO_EXTENSIONS)

        seen_hashes: Dict[str, str] = {}
        duplicates: List[Dict[str, str]] = []
        corrupted: List[str] = []
        clipping_files: List[str] = []
        silent_files: List[str] = []
        records: List[Dict[str, Any]] = []
        total_dur = 0.0

        for f in audio_files:
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            if sha in seen_hashes:
                duplicates.append({"file": f.name, "duplicate_of": seen_hashes[sha]})
            else:
                seen_hashes[sha] = f.name

            try:
                info = probe_audio(f)
                dur = float(info["duration_sec"])
                total_dur += dur
                if info.get("clipping_detected"):
                    clipping_files.append(f.name)
                if info.get("loudness_lufs", -24.0) < -55.0:
                    silent_files.append(f.name)
                records.append(
                    {
                        "filename": f.name,
                        "path": str(f),
                        "duration_sec": dur,
                        "sample_rate": info["sample_rate"],
                        "channels": info["channels"],
                        "loudness_lufs": info["loudness_lufs"],
                        "true_peak_db": info["true_peak_db"],
                        "clipping": info["clipping_detected"],
                        "transcript": "",
                    }
                )
            except Exception as exc:
                corrupted.append(f"{f.name}: {exc}")

        stats = {
            "valid_files": len(records),
            "total_duration_sec": round(total_dur, 2),
            "duplicates": duplicates,
            "corrupted": corrupted,
            "clipping_files": clipping_files,
            "silent_files": silent_files,
            "records": records,
        }
        self.db.execute(
            "UPDATE datasets SET file_count = ?, total_duration_sec = ?, stats_json = ?, updated_at = ? WHERE id = ?",
            (len(records), round(total_dur, 2), json.dumps(stats), utc_now(), dataset_id),
        )
        return self.get_dataset(dataset_id) or ds

    def split_dataset(self, dataset_id: str, train_ratio: float = 0.8, val_ratio: float = 0.1, seed: int = 42) -> Dict[str, Any]:
        ds = self.analyze_dataset(dataset_id)
        records = list(ds["stats"].get("records", []))
        rng = random.Random(seed)
        rng.shuffle(records)
        n = len(records)
        n_train = int(n * train_ratio)
        n_val = int(n * val_ratio)
        splits = {
            "train": [r["filename"] for r in records[:n_train]],
            "validation": [r["filename"] for r in records[n_train : n_train + n_val]],
            "test": [r["filename"] for r in records[n_train + n_val :]],
        }
        self.db.execute(
            "UPDATE datasets SET splits_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(splits), utc_now(), dataset_id),
        )
        return splits

    def export_metadata(self, dataset_id: str, fmt: str = "json") -> Path:
        ds = self.get_dataset(dataset_id)
        if not ds:
            raise KeyError(f"Dataset '{dataset_id}' not found.")
        ds_dir = Path(ds["directory_path"])
        records = ds["stats"].get("records", [])
        if fmt == "csv":
            out = ds_dir / "metadata.csv"
            with open(out, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=["filename", "duration_sec", "sample_rate", "channels", "transcript"])
                writer.writeheader()
                for r in records:
                    writer.writerow({k: r.get(k, "") for k in ["filename", "duration_sec", "sample_rate", "channels", "transcript"]})
            return out
        out = ds_dir / "metadata.json"
        out.write_text(json.dumps({"dataset": ds["name"], "license": ds["license"], "records": records}, indent=2), encoding="utf-8")
        return out

    def delete_dataset(self, dataset_id: str) -> bool:
        ds = self.get_dataset(dataset_id)
        if ds and ds.get("directory_path"):
            shutil.rmtree(ds["directory_path"], ignore_errors=True)
        return self.db.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,)) > 0

    @staticmethod
    def _hydrate(row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        out["stats"] = json.loads(row.get("stats_json") or "{}")
        out["splits"] = json.loads(row.get("splits_json") or "{}")
        return out


dataset_service = DatasetService()
