"""Demucs v4 audio source separation adapter (vocals, drums, bass, other, 2-stem & 6-stem)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import resolve_venv_python
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager


class DemucsEngine(BaseEngine):
    model_id = "demucs_htdemucs"
    venv_name = "env_demucs"
    supported_controls = ["model_variant", "two_stems", "output_format", "segment_sec"]

    def is_weights_ready(self) -> bool:
        return self.is_venv_ready()

    def separate(
        self,
        input_audio_path: str,
        model_variant: str = "htdemucs",
        two_stems: Optional[str] = None,
        output_format: str = "wav",
        segment_sec: Optional[int] = None,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        python_exe = resolve_venv_python(self.venv_name)
        if not python_exe:
            raise EngineNotInstalledError(
                "Demucs environment is not installed. Run install.bat (Recommended mode) to install Demucs."
            )
        inp = Path(input_audio_path)
        if not inp.exists():
            raise FileNotFoundError(f"Audio file not found: {inp}")

        if model_variant not in {"htdemucs", "htdemucs_ft", "htdemucs_6s", "hdemucs_mmi"}:
            model_variant = "htdemucs"

        run_dir = DIRS["stems"] / f"{sanitize_filename(inp.stem)}_{new_id('stems')}"
        run_dir.mkdir(parents=True, exist_ok=True)
        device = resource_manager.get_adaptive_defaults()["device"]

        def _run(run_params: Dict[str, Any]) -> Dict[str, Any]:
            if on_progress:
                on_progress("separating", 25.0, f"Running Demucs ({model_variant}) on {run_params['device']}...")
            cmd = [
                str(python_exe), "-m", "demucs.separate",
                "-n", model_variant,
                "-d", run_params["device"],
                "-o", str(run_dir),
            ]
            if two_stems:
                cmd += ["--two-stems", two_stems]
            if output_format == "mp3":
                cmd += ["--mp3", "--mp3-bitrate", "320"]
            elif output_format == "flac":
                cmd += ["--flac"]
            if run_params.get("segment_sec"):
                cmd += ["--segment", str(int(run_params["segment_sec"]))]
            cmd.append(str(inp))

            res = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
            if res.returncode != 0:
                if "out of memory" in (res.stderr or "").lower():
                    raise RuntimeError(f"CUDA out of memory in Demucs: {res.stderr[-400:]}")
                raise RuntimeError(f"Demucs separation failed (exit {res.returncode}): {res.stderr[-500:]}")

            stem_folder = run_dir / model_variant / inp.stem
            stems: Dict[str, str] = {}
            if stem_folder.exists():
                for f in sorted(stem_folder.iterdir()):
                    if f.is_file():
                        stems[f.stem] = str(f)
            if not stems:
                for f in run_dir.rglob("*.*"):
                    if f.suffix.lower() in {".wav", ".mp3", ".flac"}:
                        stems[f.stem] = str(f)
            if not stems:
                raise RuntimeError("Demucs completed but no stem files were produced.")

            if on_progress:
                on_progress("completed", 100.0, f"Extracted {len(stems)} stems.")
            return {
                "model_id": self.model_id,
                "model_variant": model_variant,
                "output_dir": str(run_dir),
                "stems": stems,
                "vocals_path": stems.get("vocals", ""),
                "instrumental_path": stems.get("no_vocals", stems.get("other", "")),
            }

        return resource_manager.run_with_oom_recovery(
            model_id=self.model_id,
            fn=_run,
            params={"device": device, "segment_sec": segment_sec},
            on_notice=(lambda msg: on_progress("oom_recovery", 35.0, msg)) if on_progress else None,
        )


demucs_engine = DemucsEngine()
