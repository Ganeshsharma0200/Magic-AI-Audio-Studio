"""Optional HeartMuLa 3B song generation adapter (Apache-2.0, uses --lazy_load true for 16GB VRAM)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import resolve_venv_python
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager


class HeartMuLaEngine(BaseEngine):
    model_id = "heartmula_3b"
    venv_name = "env_heartmula"
    supported_controls = ["lyrics", "style_prompt", "duration_sec", "cfg_scale"]

    def is_weights_ready(self) -> bool:
        return (DIRS["models"] / "heartmula_3b" / "HeartMuLa-oss-3B").exists()

    def generate_song(
        self,
        style_prompt: str,
        lyrics: str = "",
        title: str = "heartmula_song",
        duration_sec: float = 120.0,
        cfg_scale: float = 1.5,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        python_exe = resolve_venv_python(self.venv_name)
        repo_dir = DIRS["repositories"] / "heartlib"
        ckpt_dir = DIRS["models"] / "heartmula_3b"
        if not python_exe or not repo_dir.exists():
            raise EngineNotInstalledError(
                "HeartMuLa optional engine is not installed. Enable 'heartmula_3b' in Model Manager or install via Full mode."
            )

        out_path = DIRS["songs"] / f"{sanitize_filename(title)}_{new_id()}.mp3"
        lyrics_file = DIRS["songs"] / f"{new_id('lyr')}.txt"
        tags_file = DIRS["songs"] / f"{new_id('tag')}.txt"
        lyrics_file.write_text(lyrics or "[Instrumental]", encoding="utf-8")
        tags_file.write_text(style_prompt, encoding="utf-8")

        def _run(_params: Dict[str, Any]) -> Dict[str, Any]:
            if on_progress:
                on_progress("generating", 35.0, "Running HeartMuLa 3B with --lazy_load true...")
            cmd = [
                str(python_exe),
                str(repo_dir / "examples" / "run_music_generation.py"),
                f"--model_path={ckpt_dir}",
                "--version=3B",
                f"--lyrics={lyrics_file}",
                f"--tags={tags_file}",
                f"--save_path={out_path}",
                f"--max_audio_length_ms={int(duration_sec * 1000)}",
                f"--cfg_scale={cfg_scale}",
                "--lazy_load=true",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, check=False)
            if res.returncode != 0 or not out_path.exists():
                raise RuntimeError(f"HeartMuLa failed: {res.stderr[-500:]}")
            return {"output_path": str(out_path), "model_id": self.model_id}

        try:
            return resource_manager.run_with_oom_recovery(self.model_id, _run, {})
        finally:
            lyrics_file.unlink(missing_ok=True)
            tags_file.unlink(missing_ok=True)


heartmula_engine = HeartMuLaEngine()
