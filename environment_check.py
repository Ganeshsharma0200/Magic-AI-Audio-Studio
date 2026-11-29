"""Environment & prerequisite checker (Python, Git, FFmpeg, Node.js, uv, Ollama, isolated venvs)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import DIRS, load_model_registry
from backend.workers.worker_runner import resolve_venv_python


def _cmd_version(exe: str, args: list[str]) -> Optional[str]:
    found = shutil.which(exe)
    if not found:
        return None
    try:
        res = subprocess.run([found, *args], capture_output=True, text=True, timeout=5, check=False)
        out = (res.stdout or res.stderr).strip().splitlines()
        return out[0] if out else found
    except Exception:
        return found


def check_environment() -> Dict[str, object]:
    tools = {
        "python": sys.version.split()[0],
        "git": _cmd_version("git", ["--version"]),
        "ffmpeg": _cmd_version("ffmpeg", ["-version"]),
        "ffprobe": _cmd_version("ffprobe", ["-version"]),
        "node": _cmd_version("node", ["--version"]),
        "npm": _cmd_version("npm", ["--version"]),
        "uv": _cmd_version("uv", ["--version"]),
        "ollama": _cmd_version("ollama", ["--version"]),
        "nvidia_smi": _cmd_version("nvidia-smi", ["--version"]),
    }

    reg = load_model_registry()
    venvs: Dict[str, bool] = {}
    for m in reg.get("models", []):
        vn = m.get("venv", "")
        if vn and vn != "system_ollama" and vn not in venvs:
            venvs[vn] = resolve_venv_python(vn) is not None

    missing_required = [k for k in ("git", "ffmpeg") if not tools.get(k)]
    return {
        "tools": tools,
        "isolated_venvs": venvs,
        "missing_required": missing_required,
        "status": "ok" if not missing_required else "missing_prerequisites",
    }


def main() -> int:
    report = check_environment()
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
