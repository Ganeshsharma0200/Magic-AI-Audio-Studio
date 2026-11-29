"""RVC v2 singing and speech voice conversion adapter (with RMVPE pitch extraction)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import run_isolated_worker
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"


class RVCEngine(BaseEngine):
    model_id = "rvc_v2"
    venv_name = "env_rvc"
    supported_controls = [
        "input_audio_path", "checkpoint_path", "feature_index_path",
        "pitch_shift", "f0_method", "index_rate", "filter_radius", "rms_mix_rate", "protect",
    ]

    def is_weights_ready(self) -> bool:
        rvc_repo = DIRS["repositories"] / "Retrieval-based-Voice-Conversion-WebUI"
        rmvpe = DIRS["models"] / "rvc_v2" / "rmvpe.pt"
        return rvc_repo.exists() or rmvpe.exists()

    def convert_voice(
        self,
        input_audio_path: str,
        checkpoint_path: str,
        feature_index_path: str = "",
        pitch_shift: int = 0,
        f0_method: str = "rmvpe",
        index_rate: float = 0.75,
        filter_radius: int = 3,
        rms_mix_rate: float = 0.25,
        protect: float = 0.33,
        output_dir: Optional[Path] = None,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        if not self.is_venv_ready():
            raise EngineNotInstalledError(
                "RVC environment is not installed. Run install.bat (Recommended mode) to install RVC and RMVPE weights."
            )
        inp = Path(input_audio_path)
        ckpt = Path(checkpoint_path)
        if not inp.exists():
            raise FileNotFoundError(f"Input audio not found: {inp}")
        if not ckpt.exists():
            raise FileNotFoundError(f"RVC model checkpoint (.pth) not found: {ckpt}")

        dest_dir = output_dir or DIRS["stems"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        out_path = dest_dir / f"rvc_{sanitize_filename(inp.stem)}_{new_id()}.wav"

        payload = {
            "input_audio_path": str(inp),
            "output_path": str(out_path),
            "checkpoint_path": str(ckpt),
            "feature_index_path": feature_index_path,
            "pitch_shift": int(pitch_shift),
            "f0_method": f0_method if f0_method in {"rmvpe", "fcpe", "pm", "harvest"} else "rmvpe",
            "index_rate": float(index_rate),
            "filter_radius": int(filter_radius),
            "rms_mix_rate": float(rms_mix_rate),
            "protect": float(protect),
            "repo_dir": str(DIRS["repositories"] / "Retrieval-based-Voice-Conversion-WebUI"),
            "models_dir": str(DIRS["models"] / "rvc_v2"),
            "device": resource_manager.get_adaptive_defaults()["device"],
        }

        def _run(run_params: Dict[str, Any]) -> Dict[str, Any]:
            return run_isolated_worker(
                venv_name=self.venv_name,
                worker_script=WORKER_SCRIPT,
                payload=run_params,
                timeout_sec=1200,
                on_progress=on_progress,
            )

        return resource_manager.run_with_oom_recovery(
            model_id=self.model_id,
            fn=_run,
            params=payload,
            on_notice=(lambda msg: on_progress("oom_recovery", 30.0, msg)) if on_progress else None,
        )


rvc_engine = RVCEngine()
