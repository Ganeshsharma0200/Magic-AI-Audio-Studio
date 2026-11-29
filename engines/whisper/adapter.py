"""Faster-Whisper transcription and subtitle generation adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import run_isolated_worker
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3600000)
    minutes, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def segments_to_srt(segments: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for idx, seg in enumerate(segments, start=1):
        start_ts = format_srt_timestamp(float(seg.get("start", 0.0)))
        end_ts = format_srt_timestamp(float(seg.get("end", 0.0)))
        text = str(seg.get("text", "")).strip()
        lines.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
    return "\n".join(lines)


class WhisperEngine(BaseEngine):
    model_id = "faster_whisper"
    venv_name = "env_whisper"
    supported_controls = ["model_size", "language", "word_timestamps", "beam_size", "export_srt"]

    def is_weights_ready(self) -> bool:
        return self.is_venv_ready()

    def transcribe(
        self,
        input_audio_path: str,
        model_size: str = "medium",
        language: Optional[str] = None,
        word_timestamps: bool = True,
        beam_size: int = 5,
        export_srt: bool = True,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        if not self.is_venv_ready():
            raise EngineNotInstalledError(
                "Faster-Whisper environment is not installed. Run install.bat (Recommended mode) to install Faster-Whisper."
            )
        inp = Path(input_audio_path)
        if not inp.exists():
            raise FileNotFoundError(f"Audio file not found: {inp}")

        adaptive = resource_manager.get_adaptive_defaults()
        payload = {
            "input_audio_path": str(inp),
            "model_size": model_size,
            "language": language or None,
            "word_timestamps": bool(word_timestamps),
            "beam_size": int(beam_size),
            "device": adaptive["device"],
            "compute_type": adaptive["whisper_compute_type"],
            "download_root": str(DIRS["model_cache"]),
        }

        def _run(run_params: Dict[str, Any]) -> Dict[str, Any]:
            return run_isolated_worker(
                venv_name=self.venv_name,
                worker_script=WORKER_SCRIPT,
                payload=run_params,
                timeout_sec=1200,
                on_progress=on_progress,
            )

        res = resource_manager.run_with_oom_recovery(
            model_id=self.model_id,
            fn=_run,
            params=payload,
            on_notice=(lambda msg: on_progress("oom_recovery", 30.0, msg)) if on_progress else None,
        )

        srt_path = ""
        if export_srt and res.get("segments"):
            srt_content = segments_to_srt(res["segments"])
            out_srt = DIRS["outputs"] / f"{sanitize_filename(inp.stem)}_{new_id('sub')}.srt"
            out_srt.write_text(srt_content, encoding="utf-8")
            srt_path = str(out_srt)

        res["srt_path"] = srt_path
        res["model_id"] = self.model_id
        return res


whisper_engine = WhisperEngine()
