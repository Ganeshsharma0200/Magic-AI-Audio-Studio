"""Centralized GPU/VRAM/RAM resource manager with sequential loading and CUDA OOM recovery."""

from __future__ import annotations

import gc
import logging
import os
import platform
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import requests

from backend.config import PROJECT_ROOT, load_settings

logger = logging.getLogger("magic_audio.resource_manager")


@dataclass
class GPUInfo:
    available: bool = False
    name: str = "None detected"
    vram_total_mb: int = 0
    vram_used_mb: int = 0
    vram_free_mb: int = 0
    utilization_pct: int = 0
    temperature_c: Optional[int] = None
    driver_version: str = ""
    cuda_version: str = ""


@dataclass
class HardwareSnapshot:
    os_name: str
    os_version: str
    architecture: str
    cpu_model: str
    cpu_cores: int
    cpu_usage_pct: float
    ram_total_gb: float
    ram_used_gb: float
    ram_available_gb: float
    disk_total_gb: float
    disk_free_gb: float
    gpu: GPUInfo = field(default_factory=GPUInfo)
    recommended_precision: str = "fp32"
    cpu_offload_recommended: bool = True
    active_gpu_model: Optional[str] = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "os_name": self.os_name,
            "os_version": self.os_version,
            "architecture": self.architecture,
            "cpu_model": self.cpu_model,
            "cpu_cores": self.cpu_cores,
            "cpu_usage_pct": self.cpu_usage_pct,
            "ram_total_gb": round(self.ram_total_gb, 2),
            "ram_used_gb": round(self.ram_used_gb, 2),
            "ram_available_gb": round(self.ram_available_gb, 2),
            "disk_total_gb": round(self.disk_total_gb, 2),
            "disk_free_gb": round(self.disk_free_gb, 2),
            "gpu": {
                "available": self.gpu.available,
                "name": self.gpu.name,
                "vram_total_mb": self.gpu.vram_total_mb,
                "vram_used_mb": self.gpu.vram_used_mb,
                "vram_free_mb": self.gpu.vram_free_mb,
                "vram_total_gb": round(self.gpu.vram_total_mb / 1024.0, 2) if self.gpu.vram_total_mb else 0.0,
                "utilization_pct": self.gpu.utilization_pct,
                "temperature_c": self.gpu.temperature_c,
                "driver_version": self.gpu.driver_version,
                "cuda_version": self.gpu.cuda_version,
            },
            "recommended_precision": self.recommended_precision,
            "cpu_offload_recommended": self.cpu_offload_recommended,
            "active_gpu_model": self.active_gpu_model,
            "timestamp": self.timestamp,
        }


def detect_nvidia_gpu() -> GPUInfo:
    """Query nvidia-smi without requiring PyTorch to be imported in the backend process."""
    if not shutil.which("nvidia-smi"):
        return GPUInfo(available=False)
    try:
        cmd = [
            "nvidia-smi",
            "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,driver_version",
            "--format=csv,noheader,nounits",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        if res.returncode != 0 or not res.stdout.strip():
            return GPUInfo(available=False)
        first_line = res.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) < 7:
            return GPUInfo(available=False)

        cuda_ver = ""
        try:
            smi_full = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=5, check=False)
            for line in smi_full.stdout.splitlines():
                if "CUDA Version:" in line:
                    cuda_ver = line.split("CUDA Version:")[1].strip().split()[0]
                    break
        except Exception:
            pass

        temp = int(parts[5]) if parts[5].isdigit() else None
        return GPUInfo(
            available=True,
            name=parts[0],
            vram_total_mb=int(float(parts[1])),
            vram_used_mb=int(float(parts[2])),
            vram_free_mb=int(float(parts[3])),
            utilization_pct=int(float(parts[4])) if parts[4].replace(".", "", 1).isdigit() else 0,
            temperature_c=temp,
            driver_version=parts[6],
            cuda_version=cuda_ver,
        )
    except Exception as exc:
        logger.debug("nvidia-smi query failed: %s", exc)
        return GPUInfo(available=False)


def _read_ram_and_cpu() -> tuple[float, float, float, float]:
    """Read RAM (GB) and CPU usage (%) with psutil if installed, or OS fallbacks."""
    try:
        import psutil  # type: ignore

        vm = psutil.virtual_memory()
        cpu_pct = psutil.cpu_percent(interval=0.05)
        return (
            vm.total / (1024**3),
            vm.used / (1024**3),
            vm.available / (1024**3),
            float(cpu_pct),
        )
    except ImportError:
        pass

    # Linux /proc/meminfo fallback
    total_gb = 0.0
    avail_gb = 0.0
    if os.path.exists("/proc/meminfo"):
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        total_gb = int(line.split()[1]) / (1024**2)
                    elif line.startswith("MemAvailable:"):
                        avail_gb = int(line.split()[1]) / (1024**2)
        except Exception:
            pass
    return total_gb, max(0.0, total_gb - avail_gb), avail_gb, 0.0


class ResourceManager:
    """Enforces sequential GPU model loading, VRAM budgeting, Ollama unloading, and OOM recovery."""

    def __init__(self) -> None:
        self._gpu_lock = threading.Lock()
        self._active_gpu_model: Optional[str] = None
        self._unload_callbacks: Dict[str, Callable[[], None]] = {}

    def snapshot(self) -> HardwareSnapshot:
        gpu = detect_nvidia_gpu()
        ram_total, ram_used, ram_avail, cpu_pct = _read_ram_and_cpu()
        disk = shutil.disk_usage(str(PROJECT_ROOT))
        disk_total = disk.total / (1024**3)
        disk_free = disk.free / (1024**3)

        if gpu.available:
            precision = "bf16" if gpu.vram_total_mb >= 12000 else "fp16"
            offload = gpu.vram_total_mb <= 16384
        else:
            precision = "fp32"
            offload = True

        return HardwareSnapshot(
            os_name=platform.system(),
            os_version=platform.version(),
            architecture=platform.machine(),
            cpu_model=platform.processor() or platform.machine(),
            cpu_cores=os.cpu_count() or 1,
            cpu_usage_pct=cpu_pct,
            ram_total_gb=ram_total,
            ram_used_gb=ram_used,
            ram_available_gb=ram_avail,
            disk_total_gb=disk_total,
            disk_free_gb=disk_free,
            gpu=gpu,
            recommended_precision=precision,
            cpu_offload_recommended=offload,
            active_gpu_model=self._active_gpu_model,
        )

    def register_unloader(self, model_id: str, callback: Callable[[], None]) -> None:
        self._unload_callbacks[model_id] = callback

    def unload_ollama_models(self) -> None:
        """Unload any loaded Ollama models (keep_alive=0) so VRAM is freed for audio models."""
        settings = load_settings()
        if not settings.get("auto_unload_ollama", True):
            return
        base_url = settings.get("ollama_base_url", "http://127.0.0.1:11434").rstrip("/")
        try:
            ps_resp = requests.get(f"{base_url}/api/ps", timeout=2)
            if ps_resp.status_code != 200:
                return
            for m in ps_resp.json().get("models", []):
                name = m.get("name")
                if name:
                    requests.post(
                        f"{base_url}/api/generate",
                        json={"model": name, "prompt": "", "keep_alive": 0},
                        timeout=3,
                    )
                    logger.info("Unloaded Ollama model '%s' from VRAM.", name)
        except Exception:
            pass

    def release_all_gpu_models(self, except_model: Optional[str] = None) -> None:
        for mid, cb in list(self._unload_callbacks.items()):
            if mid != except_model:
                try:
                    cb()
                except Exception as exc:
                    logger.warning("Failed unloading model %s: %s", mid, exc)
        gc.collect()
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except ImportError:
            pass

    def acquire_gpu(self, model_id: str) -> None:
        """Acquire exclusive GPU slot, unloading Ollama and any previously active model."""
        self._gpu_lock.acquire()
        try:
            if model_id != "ollama":
                self.unload_ollama_models()
            if self._active_gpu_model and self._active_gpu_model != model_id:
                self.release_all_gpu_models(except_model=model_id)
            self._active_gpu_model = model_id
        except Exception:
            self._gpu_lock.release()
            raise

    def release_gpu(self, model_id: str) -> None:
        try:
            if self._active_gpu_model == model_id:
                self._active_gpu_model = None
        finally:
            if self._gpu_lock.locked():
                self._gpu_lock.release()

    def run_with_oom_recovery(
        self,
        model_id: str,
        fn: Callable[[Dict[str, Any]], Any],
        params: Dict[str, Any],
        on_notice: Optional[Callable[[str], None]] = None,
    ) -> Any:
        """
        Execute a GPU inference callable with automatic 6-step CUDA OOM recovery:
        1. Stop failed inference safely
        2. Release unused model references
        3. Clear GPU caches
        4. Reduce supported memory-intensive settings (cpu_offload, fp16, batch_size=1, smaller chunk)
        5. Retry with lower-memory configuration and notify user transparently
        6. Report failure if recovery is unsuccessful
        """
        self.acquire_gpu(model_id)
        try:
            try:
                return fn(dict(params))
            except RuntimeError as exc:
                msg = str(exc).lower()
                is_oom = ("out of memory" in msg) or ("cuda error: out of memory" in msg) or ("cublas_status_alloc_failed" in msg)
                if not is_oom:
                    raise

                logger.warning("CUDA OOM detected for %s. Starting recovery workflow.", model_id)
                self.release_all_gpu_models()
                fallback_params = dict(params)
                fallback_params["cpu_offload"] = True
                fallback_params["precision"] = "fp16"
                fallback_params["batch_size"] = 1
                if "chunk_seconds" in fallback_params:
                    fallback_params["chunk_seconds"] = max(10, int(fallback_params["chunk_seconds"]) // 2)
                if "infer_steps" in fallback_params:
                    fallback_params["infer_steps"] = max(8, int(fallback_params["infer_steps"]) // 2)

                notice = (
                    f"CUDA out-of-memory detected while running {model_id}. "
                    "Cleared GPU cache and retrying with CPU offloading, FP16 precision, and batch_size=1."
                )
                if on_notice:
                    on_notice(notice)
                return fn(fallback_params)
        finally:
            self.release_gpu(model_id)

    def get_adaptive_defaults(self) -> Dict[str, Any]:
        snap = self.snapshot()
        vram_gb = snap.gpu.vram_total_mb / 1024.0 if snap.gpu.available else 0.0
        if not snap.gpu.available:
            return {
                "device": "cpu",
                "precision": "fp32",
                "cpu_offload": True,
                "max_batch_size": 1,
                "ace_step_variant": "acestep-v15-turbo",
                "whisper_compute_type": "int8",
            }
        if vram_gb >= 15.0:
            return {
                "device": "cuda",
                "precision": "bf16",
                "cpu_offload": True,
                "max_batch_size": 2,
                "ace_step_variant": "acestep-v15-turbo",
                "whisper_compute_type": "float16",
            }
        if vram_gb >= 8.0:
            return {
                "device": "cuda",
                "precision": "fp16",
                "cpu_offload": True,
                "max_batch_size": 1,
                "ace_step_variant": "acestep-v15-turbo",
                "whisper_compute_type": "float16",
            }
        return {
            "device": "cuda",
            "precision": "fp16",
            "cpu_offload": True,
            "max_batch_size": 1,
            "ace_step_variant": "acestep-v15-turbo",
            "whisper_compute_type": "int8_float16",
        }


resource_manager = ResourceManager()
