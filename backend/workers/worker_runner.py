"""Isolated subprocess worker execution contract for per-model Python virtual environments."""

from __future__ import annotations

import json
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from backend.config import DIRS

logger = logging.getLogger("magic_audio.worker_runner")


def resolve_venv_python(venv_name: str) -> Optional[Path]:
    """Return the Python executable inside environments/<venv_name> if present."""
    if not venv_name or venv_name == "system_ollama":
        return None
    env_dir = DIRS["environments"] / venv_name
    candidates = [
        env_dir / "Scripts" / "python.exe",  # Windows
        env_dir / "bin" / "python",          # Linux / macOS / WSL2
        env_dir / "bin" / "python3",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def run_isolated_worker(
    venv_name: str,
    worker_script: Path,
    payload: Dict[str, Any],
    timeout_sec: int = 1800,
    on_progress: Optional[Callable[[str, float, str], None]] = None,
    extra_env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Execute a worker script inside its isolated virtual environment using JSON stdin/stdout IPC.
    Worker scripts emit structured progress lines prefixed with 'PROGRESS:' on stderr,
    and a single JSON result object on stdout.
    Never uses shell=True so filenames/prompts cannot inject shell commands.
    """
    python_exe = resolve_venv_python(venv_name)
    if not python_exe:
        raise RuntimeError(
            f"Isolated environment '{venv_name}' is not installed at '{DIRS['environments'] / venv_name}'. "
            "Run install.bat (or scripts/install_env.py) to install this model's dependencies."
        )
    if not worker_script.exists():
        raise FileNotFoundError(f"Worker script missing: {worker_script}")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["HF_HOME"] = str(DIRS["model_cache"])
    if extra_env:
        env.update(extra_env)

    proc = subprocess.Popen(
        [str(python_exe), str(worker_script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )

    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    proc.stdin.write(json.dumps(payload, ensure_ascii=False))
    proc.stdin.close()

    stderr_lines = []
    for line in proc.stderr:
        line_stripped = line.strip()
        stderr_lines.append(line_stripped)
        if line_stripped.startswith("PROGRESS:") and on_progress:
            try:
                evt = json.loads(line_stripped[len("PROGRESS:") :])
                on_progress(
                    str(evt.get("stage", "running")),
                    float(evt.get("progress_pct", 0.0)),
                    str(evt.get("message", "")),
                )
            except Exception:
                pass

    stdout_text = proc.stdout.read()
    ret = proc.wait(timeout=timeout_sec)

    if ret != 0:
        err_tail = "\n".join(stderr_lines[-20:])
        if "out of memory" in err_tail.lower():
            raise RuntimeError(f"CUDA out of memory in {venv_name}: {err_tail}")
        raise RuntimeError(f"Worker '{worker_script.name}' exited with code {ret}: {err_tail}")

    if not stdout_text.strip():
        raise RuntimeError(f"Worker '{worker_script.name}' produced empty stdout.")

    # Parse last JSON line in stdout
    for line in reversed(stdout_text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            return json.loads(line)
    raise RuntimeError(f"Worker '{worker_script.name}' did not return valid JSON: {stdout_text[-500:]}")
