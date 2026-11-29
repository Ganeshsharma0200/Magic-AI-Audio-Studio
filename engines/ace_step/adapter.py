"""ACE-Step 1.5 primary song generation adapter (REST API + isolated venv worker)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from backend.config import DIRS, load_settings, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import run_isolated_worker
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager

logger = logging.getLogger("magic_audio.engines.ace_step")

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"


class ACEStepEngine(BaseEngine):
    model_id = "ace_step_1_5"
    venv_name = "env_ace_step"
    supported_controls = [
        "title", "lyrics", "style_prompt", "genre", "mood", "language", "vocal_type",
        "duration_sec", "bpm", "musical_key", "instruments", "seed", "infer_steps",
        "guidance_scale", "lora_path", "lora_weight", "instrumental_only", "audio_extend_path",
    ]

    def is_weights_ready(self) -> bool:
        repo_dir = DIRS["repositories"] / "ACE-Step-1.5"
        ckpt_dir = DIRS["models"] / "ace_step_1_5"
        return (repo_dir.exists() and any(repo_dir.iterdir())) or (ckpt_dir.exists() and any(ckpt_dir.iterdir()))

    def _try_rest_api(self, payload: Dict[str, Any], output_path: Path) -> Optional[Dict[str, Any]]:
        """If the user or launcher has `uv run acestep-api` running on port 8001, call it directly."""
        settings = load_settings()
        base_url = settings.get("ace_step_api_url", "http://127.0.0.1:8001").rstrip("/")
        try:
            health = requests.get(f"{base_url}/health", timeout=2)
            if health.status_code != 200:
                return None
        except Exception:
            return None

        api_payload = {
            "prompt": payload["style_prompt"],
            "lyrics": "" if payload.get("instrumental_only") else payload.get("lyrics", ""),
            "audio_duration": float(payload.get("duration_sec", 60.0)),
            "infer_step": int(payload.get("infer_steps", 8)),
            "guidance_scale": float(payload.get("guidance_scale", 7.0)),
            "seed": payload.get("seed"),
            "bpm": payload.get("bpm"),
            "key_scale": payload.get("musical_key") or "",
            "vocal_language": payload.get("language", "en"),
            "lora_name_or_path": payload.get("lora_path") or "",
            "lora_weight": float(payload.get("lora_weight", 1.0)),
            "save_path": str(output_path),
        }
        resp = requests.post(f"{base_url}/release_task", json=api_payload, timeout=600)
        if resp.status_code != 200:
            raise RuntimeError(f"ACE-Step REST API returned HTTP {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        audio_path = data.get("audio_path") or str(output_path)
        if not Path(audio_path).exists():
            raise RuntimeError(f"ACE-Step REST API reported success but output file is missing: {audio_path}")
        return {
            "output_path": str(audio_path),
            "model_id": self.model_id,
            "backend": "ace_step_rest_api",
            "seed": data.get("seed", payload.get("seed")),
        }

    def generate_song(
        self,
        style_prompt: str,
        lyrics: str = "",
        title: str = "Untitled Song",
        duration_sec: float = 60.0,
        bpm: Optional[int] = None,
        musical_key: str = "",
        language: str = "en",
        seed: Optional[int] = None,
        infer_steps: int = 8,
        guidance_scale: float = 7.0,
        instrumental_only: bool = False,
        lora_path: str = "",
        lora_weight: float = 1.0,
        audio_extend_path: str = "",
        variant: str = "acestep-v15-turbo",
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        out_dir = DIRS["instrumentals"] if instrumental_only else DIRS["songs"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{sanitize_filename(title)}_{new_id()}.wav"

        adaptive = resource_manager.get_adaptive_defaults()
        payload = {
            "style_prompt": style_prompt,
            "lyrics": "[Instrumental]" if instrumental_only else lyrics,
            "title": title,
            "duration_sec": max(10.0, min(600.0, float(duration_sec))),
            "bpm": bpm,
            "musical_key": musical_key,
            "language": language,
            "seed": seed,
            "infer_steps": int(infer_steps),
            "guidance_scale": float(guidance_scale),
            "instrumental_only": instrumental_only,
            "lora_path": lora_path,
            "lora_weight": float(lora_weight),
            "audio_extend_path": audio_extend_path,
            "variant": variant,
            "output_path": str(out_path),
            "repo_dir": str(DIRS["repositories"] / "ACE-Step-1.5"),
            "models_dir": str(DIRS["models"] / "ace_step_1_5"),
            "precision": adaptive["precision"],
            "cpu_offload": adaptive["cpu_offload"],
        }

        def _run(run_params: Dict[str, Any]) -> Dict[str, Any]:
            if on_progress:
                on_progress("loading_model", 15.0, "Preparing ACE-Step 1.5 engine (unloading LLM if loaded).")
            api_res = self._try_rest_api(run_params, out_path)
            if api_res:
                return api_res
            if not self.is_venv_ready():
                raise EngineNotInstalledError(
                    "ACE-Step 1.5 environment is not installed. Run install.bat (Recommended mode) to install ACE-Step 1.5 and download weights."
                )
            return run_isolated_worker(
                venv_name=self.venv_name,
                worker_script=WORKER_SCRIPT,
                payload=run_params,
                timeout_sec=1800,
                on_progress=on_progress,
            )

        return resource_manager.run_with_oom_recovery(
            model_id=self.model_id,
            fn=_run,
            params=payload,
            on_notice=(lambda msg: on_progress("oom_recovery", 25.0, msg)) if on_progress else None,
        )


ace_step_engine = ACEStepEngine()
