"""Hardware auto-detection utility for Magic AI Audio Studio."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from resource_manager.manager import resource_manager


def main() -> int:
    snap = resource_manager.snapshot().to_dict()
    adaptive = resource_manager.get_adaptive_defaults()
    report = {"hardware": snap, "adaptive_defaults": adaptive}
    print(json.dumps(report, indent=2))

    gpu = snap["gpu"]
    if gpu["available"]:
        print(f"\n[OK] NVIDIA GPU detected: {gpu['name']} ({gpu['vram_total_gb']} GB VRAM, Driver {gpu['driver_version']}, CUDA {gpu['cuda_version']})")
        if gpu["vram_total_gb"] >= 15.0:
            print("[OK] 16 GB+ VRAM tier: Recommended mode (ACE-Step 1.5, Chatterbox, RVC, Demucs, Faster-Whisper) fully supported.")
        elif gpu["vram_total_gb"] >= 8.0:
            print("[INFO] 8-12 GB VRAM tier: CPU offloading + FP16 will be enabled automatically.")
        else:
            print("[WARN] Low VRAM detected (<8 GB): Use ACE-Step 2B turbo + Chatterbox Nano/CPU fallback.")
    else:
        print("\n[WARN] No NVIDIA GPU detected. CPU fallback mode will be used where supported (audio editing, mastering, video, Chatterbox Nano, Whisper int8).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
