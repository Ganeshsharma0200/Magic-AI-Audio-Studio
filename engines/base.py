"""Common engine interfaces and commercial license enforcement for Magic AI Audio Studio."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.config import load_model_registry, load_settings
from backend.workers.worker_runner import resolve_venv_python

ProgressFn = Callable[[str, float, str], None]


class CommercialLicenseError(PermissionError):
    """Raised when a non-commercial model is invoked while Commercial Mode is enabled."""


class EngineNotInstalledError(RuntimeError):
    """Raised when an AI engine's isolated environment or weights are not installed locally."""


@dataclass
class EngineStatus:
    model_id: str
    name: str
    category: str
    installed: bool
    venv_ready: bool
    weights_ready: bool
    commercial_allowed: bool
    license: str
    weights_license: str
    supported_controls: List[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_id": self.model_id,
            "name": self.name,
            "category": self.category,
            "installed": self.installed,
            "venv_ready": self.venv_ready,
            "weights_ready": self.weights_ready,
            "commercial_allowed": self.commercial_allowed,
            "license": self.license,
            "weights_license": self.weights_license,
            "supported_controls": self.supported_controls,
            "notes": self.notes,
        }


def enforce_commercial_policy(model_id: str, allow_noncommercial_override: bool = False) -> None:
    """Block non-commercial pretrained weights when Commercial Mode is active unless user confirms override."""
    settings = load_settings()
    if not settings.get("commercial_mode", True) or allow_noncommercial_override:
        return
    reg = load_model_registry()
    for m in reg.get("models", []):
        if m["id"] == model_id:
            if not m.get("commercial_allowed", True):
                raise CommercialLicenseError(
                    f"Model '{m['name']}' uses weights licensed under '{m['weights_license']}', which restricts commercial use. "
                    "Switch to a permissively licensed engine (e.g., ACE-Step 1.5 MIT or Chatterbox MIT) or disable Commercial Mode / confirm non-commercial override."
                )
            return


class BaseEngine:
    model_id: str = ""
    venv_name: str = ""
    supported_controls: List[str] = []

    def get_manifest(self) -> Dict[str, Any]:
        reg = load_model_registry()
        for m in reg.get("models", []):
            if m["id"] == self.model_id:
                return m
        return {}

    def is_venv_ready(self) -> bool:
        return resolve_venv_python(self.venv_name) is not None

    def is_weights_ready(self) -> bool:
        return False

    def status(self) -> EngineStatus:
        m = self.get_manifest()
        venv_ok = self.is_venv_ready()
        weights_ok = self.is_weights_ready()
        return EngineStatus(
            model_id=self.model_id,
            name=m.get("name", self.model_id),
            category=m.get("category", "unknown"),
            installed=venv_ok and weights_ok,
            venv_ready=venv_ok,
            weights_ready=weights_ok,
            commercial_allowed=bool(m.get("commercial_allowed", True)),
            license=m.get("license", "Unknown"),
            weights_license=m.get("weights_license", "Unknown"),
            supported_controls=list(self.supported_controls),
            notes=m.get("notes", ""),
        )
