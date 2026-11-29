"""Isolated venv worker for ACE-Step 1.5 local inference (runs inside environments/env_ace_step)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def emit_progress(stage: str, pct: float, message: str) -> None:
    print(f"PROGRESS:{json.dumps({'stage': stage, 'progress_pct': pct, 'message': message})}", file=sys.stderr, flush=True)


def main() -> None:
    payload = json.loads(sys.stdin.read())
    repo_dir = Path(payload["repo_dir"])
    if repo_dir.exists() and str(repo_dir) not in sys.path:
        sys.path.insert(0, str(repo_dir))

    emit_progress("initializing", 20.0, "Loading ACE-Step 1.5 handler...")
    try:
        from acestep.handler import AceStepHandler  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            f"ACE-Step package not importable from '{repo_dir}'. Ensure `uv sync` or `pip install -e .` completed in env_ace_step. ({exc})"
        ) from exc

    output_path = Path(payload["output_path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)

    handler = AceStepHandler()
    init_status = handler.initialize_service(
        project_root=str(repo_dir),
        config_path=payload.get("variant", "acestep-v15-turbo"),
        device="cuda" if os.environ.get("CUDA_VISIBLE_DEVICES", "0") != "" else "auto",
        offload_to_cpu=bool(payload.get("cpu_offload", True)),
    )
    emit_progress("generating", 50.0, f"Generating {payload['duration_sec']}s audio via ACE-Step 1.5...")

    lora_path = payload.get("lora_path") or ""
    if lora_path and hasattr(handler, "load_lora"):
        handler.load_lora(lora_path, lora_weight=float(payload.get("lora_weight", 1.0)))

    result = handler.generate_music(
        captions=payload["style_prompt"],
        lyrics=payload.get("lyrics", ""),
        audio_duration=float(payload.get("duration_sec", 60.0)),
        inference_steps=int(payload.get("infer_steps", 8)),
        guidance_scale=float(payload.get("guidance_scale", 7.0)),
        seed=payload.get("seed"),
        bpm=payload.get("bpm"),
        key_scale=payload.get("musical_key") or "",
        vocal_language=payload.get("language", "en"),
        save_path=str(output_path),
    )

    final_path = str(result.get("audio_path", output_path)) if isinstance(result, dict) else str(output_path)
    if not Path(final_path).exists():
        raise RuntimeError(f"ACE-Step generation finished without writing expected file: {final_path}")

    emit_progress("completed", 100.0, "ACE-Step 1.5 generation complete.")
    print(json.dumps({"output_path": final_path, "model_id": "ace_step_1_5", "init_status": str(init_status)}))


if __name__ == "__main__":
    main()
