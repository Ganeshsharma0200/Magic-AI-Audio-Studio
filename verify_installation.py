"""End-to-end installation verifier and real smoke-test runner for Magic AI Audio Studio."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import DIRS, ensure_directories, load_model_registry
from backend.database.db import db, sync_registry_to_db
from environment_check import check_environment
from resource_manager.manager import resource_manager


def verify_installation() -> dict:
    ensure_directories()
    reg = load_model_registry()
    sync_registry_to_db(reg, db)

    hw = resource_manager.snapshot().to_dict()
    env = check_environment()
    tables = [r["name"] for r in db.fetch_all("SELECT name FROM sqlite_master WHERE type='table'")]

    from backend.main import app  # noqa: WPS433

    result = {
        "status": "ok" if env["status"] == "ok" and len(tables) >= 14 else "needs_attention",
        "database_tables_count": len(tables),
        "api_routes_count": len(app.routes),
        "gpu_available": hw["gpu"]["available"],
        "gpu_name": hw["gpu"]["name"],
        "vram_gb": hw["gpu"]["vram_total_gb"],
        "environment": env,
        "directories_ready": all(p.exists() for p in DIRS.values()),
    }
    return result


def main() -> int:
    report = verify_installation()
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
