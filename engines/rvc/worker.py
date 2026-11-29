"""Isolated venv worker for RVC v2 inference (runs inside environments/env_rvc)."""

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

    models_dir = Path(payload["models_dir"])
    os.environ.setdefault("rmvpe_root", str(models_dir))
    os.environ.setdefault("weight_root", str(Path(payload["checkpoint_path"]).parent))
    os.environ.setdefault("index_root", str(Path(payload["feature_index_path"]).parent) if payload.get("feature_index_path") else str(models_dir))

    emit_progress("loading_model", 20.0, "Loading RVC v2 VC pipeline and RMVPE...")
    try:
        from configs.config import Config  # type: ignore
        from infer.modules.vc.modules import VC  # type: ignore
        import soundfile as sf  # type: ignore
    except ImportError as exc:
        raise RuntimeError(f"RVC repository modules not available in env_rvc ({repo_dir}): {exc}") from exc

    config = Config()
    if payload.get("device") == "cpu":
        config.device = "cpu"
        config.is_half = False

    vc = VC(config)
    vc.get_vc(Path(payload["checkpoint_path"]).name)

    emit_progress("converting", 55.0, f"Converting vocals with F0={payload['f0_method']}, pitch={payload['pitch_shift']}...")
    info, (sr, audio_opt) = vc.vc_single(
        sid=0,
        input_audio_path=payload["input_audio_path"],
        f0_up_key=int(payload["pitch_shift"]),
        f0_file=None,
        f0_method=payload["f0_method"],
        file_index=payload.get("feature_index_path") or "",
        file_index2="",
        index_rate=float(payload.get("index_rate", 0.75)),
        filter_radius=int(payload.get("filter_radius", 3)),
        resample_sr=0,
        rms_mix_rate=float(payload.get("rms_mix_rate", 0.25)),
        protect=float(payload.get("protect", 0.33)),
    )
    if audio_opt is None:
        raise RuntimeError(f"RVC voice conversion failed: {info}")

    out_path = Path(payload["output_path"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio_opt, sr)
    emit_progress("completed", 100.0, "RVC voice conversion completed.")
    print(json.dumps({"output_path": str(out_path), "sample_rate": int(sr), "info": str(info), "model_id": "rvc_v2"}))


if __name__ == "__main__":
    main()
