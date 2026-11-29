"""Optional YuE2, OpenVoice V2, F5-TTS, and AudioCraft/MusicGen adapters with strict license/VRAM guards."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import new_id
from backend.workers.worker_runner import resolve_venv_python
from engines.base import BaseEngine, EngineNotInstalledError, ProgressFn, enforce_commercial_policy
from resource_manager.manager import resource_manager


class YuEEngine(BaseEngine):
    model_id = "yue_2"
    venv_name = "env_yue"
    supported_controls = ["lyrics", "style_prompt", "cot_mode"]

    def is_weights_ready(self) -> bool:
        return (DIRS["models"] / "yue_2").exists() and any((DIRS["models"] / "yue_2").iterdir())

    def generate_song(
        self,
        style_prompt: str,
        lyrics: str,
        allow_noncommercial_override: bool = False,
        allow_low_vram_experimental: bool = False,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id, allow_noncommercial_override=allow_noncommercial_override)
        snap = resource_manager.snapshot()
        vram_gb = snap.gpu.vram_total_mb / 1024.0 if snap.gpu.available else 0.0
        if vram_gb < 22.0 and not allow_low_vram_experimental:
            raise RuntimeError(
                f"YuE2 officially requires >=24 GB VRAM (detected {vram_gb:.1f} GB). "
                "Use ACE-Step 1.5 (default) or explicitly enable experimental low-memory mode."
            )
        if not self.is_venv_ready():
            raise EngineNotInstalledError("YuE2 optional environment is not installed. Enable and install it from Model Manager.")
        raise EngineNotInstalledError("YuE2 runtime detected; ensure YuE2-3B weights are downloaded in models/yue_2.")


class OpenVoiceEngine(BaseEngine):
    model_id = "openvoice_v2"
    venv_name = "env_openvoice"
    supported_controls = ["text", "reference_audio_path", "language", "tau"]

    def is_weights_ready(self) -> bool:
        return (DIRS["models"] / "openvoice_v2" / "checkpoints_v2").exists()

    def synthesize_speech(
        self,
        text: str,
        reference_audio_path: str,
        language: str = "en",
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id)
        if language.lower() not in {"en", "es", "fr", "zh", "ja", "ko"}:
            raise ValueError("OpenVoice V2 natively supports EN, ES, FR, ZH, JA, KO. Use Chatterbox Multilingual for Hindi.")
        if not self.is_venv_ready() or not self.is_weights_ready():
            raise EngineNotInstalledError("OpenVoice V2 optional engine is not installed. Install it from Model Manager.")
        raise EngineNotInstalledError("OpenVoice V2 checkpoints verified; invoke via env_openvoice worker.")


class F5TTSEngine(BaseEngine):
    model_id = "f5_tts"
    venv_name = "env_f5_tts"
    supported_controls = ["text", "reference_audio_path", "ref_text", "speed"]

    def is_weights_ready(self) -> bool:
        return (DIRS["models"] / "f5_tts").exists() and any((DIRS["models"] / "f5_tts").iterdir())

    def synthesize_speech(
        self,
        text: str,
        reference_audio_path: str,
        ref_text: str = "",
        speed: float = 1.0,
        allow_noncommercial_override: bool = False,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id, allow_noncommercial_override=allow_noncommercial_override)
        python_exe = resolve_venv_python(self.venv_name)
        if not python_exe:
            raise EngineNotInstalledError("F5-TTS optional engine is not installed. Install it from Model Manager.")
        import subprocess

        out_path = DIRS["voiceovers"] / f"f5tts_{new_id()}.wav"
        cmd = [
            str(python_exe), "-m", "f5_tts.infer.infer_cli",
            "--ref_audio", str(reference_audio_path),
            "--ref_text", ref_text,
            "--gen_text", text,
            "--speed", str(speed),
            "--output_dir", str(out_path.parent),
            "--output_file", out_path.name,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
        if res.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"F5-TTS failed: {res.stderr[-400:]}")
        return {"output_path": str(out_path), "model_id": self.model_id}


class AudioCraftEngine(BaseEngine):
    model_id = "audiocraft_musicgen"
    venv_name = "env_audiocraft"
    supported_controls = ["style_prompt", "duration_sec", "temperature", "top_k"]

    def is_weights_ready(self) -> bool:
        return self.is_venv_ready()

    def generate_instrumental(
        self,
        style_prompt: str,
        duration_sec: float = 30.0,
        allow_noncommercial_override: bool = False,
        on_progress: Optional[ProgressFn] = None,
    ) -> Dict[str, Any]:
        enforce_commercial_policy(self.model_id, allow_noncommercial_override=allow_noncommercial_override)
        if not self.is_venv_ready():
            raise EngineNotInstalledError(
                "AudioCraft / MusicGen optional environment is not installed. "
                "For commercial-safe instrumentals, use ACE-Step 1.5 Instrumental Mode (MIT)."
            )
        raise EngineNotInstalledError("AudioCraft environment ready; ensure musicgen-medium weights are cached.")


yue_engine = YuEEngine()
openvoice_engine = OpenVoiceEngine()
f5_tts_engine = F5TTSEngine()
audiocraft_engine = AudioCraftEngine()
