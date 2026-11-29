"""Automated model downloader CLI supporting Minimal, Recommended, Full, and Custom install modes."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import DIRS, ensure_directories, load_model_registry
from download_manager.manager import download_manager


def _hf_snapshot(repo_id: str, local_dir: Path) -> None:
    local_dir.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import snapshot_download  # type: ignore

        print(f"  [HF] Downloading {repo_id} -> {local_dir}")
        snapshot_download(
            repo_id=repo_id,
            local_dir=str(local_dir),
            cache_dir=str(DIRS["model_cache"]),
            resume_download=True,
            token=os.environ.get("HF_TOKEN") or None,
        )
    except ImportError:
        hf_cli = shutil.which("huggingface-cli") or shutil.which("hf")
        if not hf_cli:
            raise RuntimeError("Install huggingface-hub (`pip install huggingface-hub`) to download Hugging Face weights.")
        subprocess.run([hf_cli, "download", repo_id, "--local-dir", str(local_dir)], check=True)


def download_selected_models(mode: str, custom_ids: List[str] | None = None, dry_run: bool = False) -> int:
    ensure_directories()
    reg = load_model_registry()
    models_by_id = {m["id"]: m for m in reg.get("models", [])}

    if custom_ids:
        selected = [mid for mid in custom_ids if mid in models_by_id]
    else:
        selected = reg.get("install_modes", {}).get(mode, [])

    if not selected:
        print(f"[ERROR] No models found for mode='{mode}'.")
        return 1

    print(f"Magic AI Audio Studio — Model Downloader (mode={mode}, models={len(selected)})")
    for mid in selected:
        m = models_by_id[mid]
        print(f"\n==> {m['name']} [{mid}] | License: {m['license']} / Weights: {m['weights_license']}")
        if not m.get("commercial_allowed", True):
            print("    [LICENSE NOTICE] Pretrained weights are Non-Commercial (CC-BY-NC-4.0).")
        if dry_run:
            print(f"    [DRY-RUN] Would download from {m['download_source']}: {m['model_identifier']}")
            continue

        src = m["download_source"]
        target_dir = DIRS["models"] / mid
        if src == "huggingface":
            _hf_snapshot(m["model_identifier"], target_dir)
            if m.get("codec_identifier"):
                _hf_snapshot(m["codec_identifier"], target_dir / "HeartCodec-oss")
            if m.get("base_config_identifier"):
                _hf_snapshot(m["base_config_identifier"], target_dir)
        elif src == "official_url" and m.get("download_url"):
            dl = download_manager.enqueue_file_download(
                model_id=mid,
                source_url=m["download_url"],
                target_path=target_dir / Path(m["download_url"]).name,
                expected_sha256=m.get("checksum_sha256") or "",
                start_async=False,
            )
            download_manager.run_download_sync(dl["id"])
        elif src == "ollama":
            if shutil.which("ollama"):
                subprocess.run(["ollama", "pull", m["model_identifier"]], check=False)
            else:
                print("    [WARN] Ollama CLI not found on PATH. Install from https://ollama.com and run `ollama pull qwen2.5:3b`.")
        elif src == "pypi_and_torchhub":
            print("    [INFO] Demucs weights auto-download on first run via PyTorch Hub inside env_demucs.")

    print("\nModel download step finished.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Download pretrained model weights for Magic AI Audio Studio.")
    parser.add_argument("--mode", choices=["minimal", "recommended", "full", "custom"], default="recommended")
    parser.add_argument("--models", nargs="*", help="Model IDs when using --mode custom")
    parser.add_argument("--dry-run", action="store_true", help="Print planned downloads without fetching weights")
    args = parser.parse_args()
    return download_selected_models(args.mode, args.models, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
