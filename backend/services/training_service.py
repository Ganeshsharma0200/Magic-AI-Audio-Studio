"""Custom Model Fine-Tuning Studio service (ACE-Step LoRA/LoKr, RVC singing voice, F5-TTS speech)."""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import Database, db, new_id, utc_now
from backend.workers.worker_runner import resolve_venv_python

TRAINING_CAPABILITIES: Dict[str, Dict[str, Any]] = {
    "music_lora": {
        "model_id": "ace_step_1_5",
        "venv": "env_ace_step",
        "methods": ["lora", "lokr"],
        "settings": ["learning_rate", "batch_size", "grad_accum", "epochs", "mixed_precision", "grad_checkpointing", "lora_rank", "lora_alpha", "checkpoint_interval", "seed"],
    },
    "singing_rvc": {
        "model_id": "rvc_v2",
        "venv": "env_rvc",
        "methods": ["rvc_v2_48k"],
        "settings": ["batch_size", "epochs", "f0_method", "sample_rate", "checkpoint_interval", "seed"],
    },
    "speech_tts": {
        "model_id": "f5_tts",
        "venv": "env_f5_tts",
        "methods": ["f5_tts_finetune"],
        "settings": ["learning_rate", "batch_size", "grad_accum", "epochs", "mixed_precision", "checkpoint_interval", "seed"],
        "note": "Chatterbox does not ship a general fine-tuning CLI; F5-TTS is used as the verified trainable speech fine-tuning engine (note: CC-BY-NC-4.0 base weights).",
    },
}


class TrainingService:
    def __init__(self, database: Optional[Database] = None) -> None:
        self.db = database or db
        self._active_procs: Dict[str, subprocess.Popen] = {}

    def list_sessions(self) -> List[Dict[str, Any]]:
        rows = self.db.fetch_all("SELECT * FROM training_sessions ORDER BY created_at DESC")
        for r in rows:
            r["config"] = json.loads(r.get("config_json") or "{}")
            r["metrics_history"] = json.loads(r.get("metrics_history_json") or "[]")
            r["checkpoints"] = self.db.fetch_all(
                "SELECT * FROM training_checkpoints WHERE session_id = ? ORDER BY epoch ASC", (r["id"],)
            )
        return rows

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        r = self.db.fetch_one("SELECT * FROM training_sessions WHERE id = ?", (session_id,))
        if not r:
            return None
        r["config"] = json.loads(r.get("config_json") or "{}")
        r["metrics_history"] = json.loads(r.get("metrics_history_json") or "[]")
        r["checkpoints"] = self.db.fetch_all(
            "SELECT * FROM training_checkpoints WHERE session_id = ? ORDER BY epoch ASC", (session_id,)
        )
        return r

    def create_session(
        self,
        name: str,
        category: str,
        dataset_id: str,
        config: Dict[str, Any],
        voice_profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if category not in TRAINING_CAPABILITIES:
            raise ValueError(f"Unsupported training category '{category}'. Choose from {list(TRAINING_CAPABILITIES.keys())}.")
        cap = TRAINING_CAPABILITIES[category]
        session_id = new_id("train")
        log_path = DIRS["logs"] / f"training_{session_id}.log"
        now = utc_now()
        self.db.execute(
            """
            INSERT INTO training_sessions (
                id, name, category, model_id, dataset_id, voice_profile_id, status,
                current_epoch, total_epochs, current_step, learning_rate, config_json,
                metrics_history_json, log_path, error_message, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'created', 0, ?, 0, ?, ?, '[]', ?, '', ?, ?)
            """,
            (
                session_id,
                name.strip(),
                category,
                cap["model_id"],
                dataset_id,
                voice_profile_id,
                int(config.get("epochs", 50)),
                float(config.get("learning_rate", 1e-4)),
                json.dumps(config),
                str(log_path),
                now,
                now,
            ),
        )
        return self.get_session(session_id) or {"id": session_id}

    def start_session(self, session_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Training session '{session_id}' not found.")
        cap = TRAINING_CAPABILITIES[session["category"]]
        python_exe = resolve_venv_python(cap["venv"])
        if not python_exe:
            msg = f"Training environment '{cap['venv']}' is not installed. Run install.bat to install {cap['model_id']}."
            self.db.execute(
                "UPDATE training_sessions SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (msg, utc_now(), session_id),
            )
            raise RuntimeError(msg)

        ds = self.db.fetch_one("SELECT * FROM datasets WHERE id = ?", (session["dataset_id"],))
        if not ds or not Path(ds["directory_path"]).exists():
            raise FileNotFoundError("Dataset directory not found for training session.")

        out_dir = DIRS["models"] / "trained" / f"{sanitize_filename(session['name'])}_{session_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        cfg = session["config"]
        cmd = self._build_training_command(python_exe, session["category"], Path(ds["directory_path"]), out_dir, cfg)

        now = utc_now()
        self.db.execute(
            "UPDATE training_sessions SET status = 'running', started_at = ?, error_message = '', updated_at = ? WHERE id = ?",
            (now, now, session_id),
        )
        t = threading.Thread(target=self._run_training_proc, args=(session_id, cmd, Path(session["log_path"]), out_dir), daemon=True)
        t.start()
        return self.get_session(session_id) or session

    def stop_session(self, session_id: str) -> bool:
        proc = self._active_procs.get(session_id)
        if proc and proc.poll() is None:
            proc.terminate()
        self.db.execute(
            "UPDATE training_sessions SET status = 'stopped', updated_at = ? WHERE id = ?",
            (utc_now(), session_id),
        )
        return True

    def _build_training_command(self, python_exe: Path, category: str, dataset_dir: Path, out_dir: Path, cfg: Dict[str, Any]) -> List[str]:
        if category == "music_lora":
            repo = DIRS["repositories"] / "ACE-Step-1.5"
            return [
                str(python_exe), str(repo / "train.py"),
                "--dataset_dir", str(dataset_dir),
                "--output_dir", str(out_dir),
                "--epochs", str(int(cfg.get("epochs", 20))),
                "--learning_rate", str(float(cfg.get("learning_rate", 1e-4))),
                "--lora_rank", str(int(cfg.get("lora_rank", 16))),
                "--lora_alpha", str(int(cfg.get("lora_alpha", 32))),
            ]
        if category == "singing_rvc":
            repo = DIRS["repositories"] / "Retrieval-based-Voice-Conversion-WebUI"
            return [
                str(python_exe), str(repo / "infer" / "modules" / "train" / "train.py"),
                "-e", out_dir.name,
                "-sr", str(cfg.get("sample_rate", "48k")),
                "-f0", "1",
                "-bs", str(int(cfg.get("batch_size", 4))),
                "-te", str(int(cfg.get("epochs", 100))),
                "-se", str(int(cfg.get("checkpoint_interval", 20))),
            ]
        return [
            str(python_exe), "-m", "f5_tts.train.finetune_cli",
            "--dataset_name", str(dataset_dir),
            "--epochs", str(int(cfg.get("epochs", 30))),
            "--batch_size_per_gpu", str(int(cfg.get("batch_size", 4))),
            "--learning_rate", str(float(cfg.get("learning_rate", 1e-5))),
        ]

    def _run_training_proc(self, session_id: str, cmd: List[str], log_path: Path, out_dir: Path) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(log_path, "w", encoding="utf-8") as log_f:
                proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, text=True)
                self._active_procs[session_id] = proc
                ret = proc.wait()
            if ret == 0:
                self.db.execute(
                    "UPDATE training_sessions SET status = 'completed', completed_at = ?, updated_at = ? WHERE id = ?",
                    (utc_now(), utc_now(), session_id),
                )
            else:
                self.db.execute(
                    "UPDATE training_sessions SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                    (f"Training process exited with code {ret}. Inspect {log_path.name} for details.", utc_now(), session_id),
                )
        except Exception as exc:
            self.db.execute(
                "UPDATE training_sessions SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (str(exc), utc_now(), session_id),
            )
        finally:
            self._active_procs.pop(session_id, None)


training_service = TrainingService()
