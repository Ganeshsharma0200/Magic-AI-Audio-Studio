"""Chatterbox Multilingual V3 / Turbo / Nano instant voice cloning adapter."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import run_isolated_worker
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from engines.mastering.engine import apply_audio_edits, merge_audio_files
from resource_manager.manager import resource_manager

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"


def segment_script(text: str, max_chars: int = 260) -> List[str]:
    """Naturally segment long-form scripts by paragraphs and sentences without mid-word cuts."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    chunks: List[str] = []
    for para in paragraphs:
        sentences = re.split(r"(?<=[.!?।])\s+", para)
        buf = ""
        for s in sentences:
            s = s.strip()
            if not s:
                continue
            if len(buf) + len(s) + 1 <= max_chars:
                buf = f"{buf} {s}".strip()
            else:
                if buf:
                    chunks.append(buf)
                if len(s) <= max_chars:
                    buf = s
                else:
                    words = s.split()
                    cur = ""
                    for w in words:
                        if len(cur) + len(w) + 1 <= max_chars:
                            cur = f"{cur} {w}".strip()
                        else:
                            if cur:
                                chunks.append(cur)
                            cur = w
                    buf = cur
        if buf:
            chunks.append(buf)
    return chunks or [text.strip()]


class ChatterboxEngine(BaseEngine):
    model_id = "chatterbox_multilingual"
    venv_name = "env_chatterbox"
    supported_controls = [
        "text", "reference_audio_path", "language", "exaggeration", "cfg_weight",
        "speed", "pitch_semitones", "variant", "crossfade_ms",
    ]

    def is_weights_ready(self) -> bool:
        repo_dir = DIRS["repositories"] / "chatterbox"
        cache_dir = DIRS["model_cache"]
        return repo_dir.exists() or any(cache_dir.glob("*chatterbox*"))

    def synthesize_speech(
        self,
        text: str,
        reference_audio_path: str,
        language: str = "en",
        exaggeration: float = 0.5,
        cfg_weight: float = 0.5,
        speed: float = 1.0,
        pitch_semitones: float = 0.0,
        variant: str = "multilingual",
        title: str = "voiceover",
        crossfade_ms: int = 40,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        if not self.is_venv_ready():
            raise EngineNotInstalledError(
                "Chatterbox TTS environment is not installed. Run install.bat (Recommended mode) to install Chatterbox."
            )
        ref_path = Path(reference_audio_path)
        if not ref_path.exists():
            raise FileNotFoundError(f"Reference voice audio not found: {ref_path}")

        chunks = segment_script(text)
        run_id = new_id("vo")
        seg_dir = DIRS["voiceovers"] / f"{sanitize_filename(title)}_{run_id}_segments"
        seg_dir.mkdir(parents=True, exist_ok=True)
        final_path = DIRS["voiceovers"] / f"{sanitize_filename(title)}_{run_id}.wav"

        payload = {
            "chunks": chunks,
            "reference_audio_path": str(ref_path),
            "language": language,
            "exaggeration": float(exaggeration),
            "cfg_weight": float(cfg_weight),
            "variant": variant,
            "segment_dir": str(seg_dir),
            "device": resource_manager.get_adaptive_defaults()["device"],
        }

        def _run(run_params: Dict[str, Any]) -> Dict[str, Any]:
            return run_isolated_worker(
                venv_name=self.venv_name,
                worker_script=WORKER_SCRIPT,
                payload=run_params,
                timeout_sec=1800,
                on_progress=on_progress,
            )

        res = resource_manager.run_with_oom_recovery(
            model_id=self.model_id,
            fn=_run,
            params=payload,
            on_notice=(lambda msg: on_progress("oom_recovery", 30.0, msg)) if on_progress else None,
        )

        segment_paths = [Path(p) for p in res.get("segment_paths", []) if Path(p).exists()]
        if not segment_paths:
            raise RuntimeError("Chatterbox worker returned no generated audio segments.")

        raw_joined = seg_dir / "joined_raw.wav"
        merge_audio_files(segment_paths, raw_joined, crossfade_ms=crossfade_ms)

        edits: Dict[str, Any] = {"preset": "voiceover", "limit": True}
        if abs(speed - 1.0) > 0.01:
            edits["tempo"] = speed
        if abs(pitch_semitones) > 0.01:
            edits["pitch_semitones"] = pitch_semitones

        mastered = apply_audio_edits(raw_joined, edits, output_dir=DIRS["voiceovers"])
        Path(mastered["output_audio_path"]).replace(final_path)
        mastered["output_audio_path"] = str(final_path)
        return {
            "output_path": str(final_path),
            "segment_paths": [str(p) for p in segment_paths],
            "chunk_count": len(chunks),
            "model_id": self.model_id,
            "duration_sec": mastered.get("duration_sec", 0.0),
            "loudness_lufs": mastered.get("loudness_lufs"),
        }


chatterbox_engine = ChatterboxEngine()
