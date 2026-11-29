# Troubleshooting Guide — Magic AI Audio Studio V1.0

| Issue | Cause | Solution |
| :--- | :--- | :--- |
| **CUDA Out of Memory (OOM)** | Large model + active LLM or high batch size | Built-in 6-step recovery clears GPU cache, unloads Ollama (`keep_alive=0`), enables CPU offload + FP16, and retries at `batch_size=1`. Close other GPU apps if it persists. |
| **CommercialLicenseError** | Invoking F5-TTS, MusicGen, or YuE2 while Commercial Mode is ON | Switch to MIT/Apache-2.0 models (ACE-Step 1.5, Chatterbox, RVC) or disable Commercial Mode in **Settings** for non-commercial projects. |
| **Faster-Whisper CUDA/cuDNN error** | Missing CUDA 12 / cuDNN 9 DLLs on Windows | The worker automatically falls back to `cpu` + `int8`. For GPU acceleration, install NVIDIA CUDA 12 + cuDNN 9 or copy cuDNN DLLs onto `PATH`. |
| **Download interrupted by network drop** | Unstable internet during large weight downloads | Click **Resume** in **Download Manager** (or re-run `download_models.py`). Partial `.part` files resume via HTTP Range 206 and verify SHA-256 on completion. |
| **Backend or venv broken after update** | Corrupted Python environment | Double-click **`repair.bat`** to rebuild `env_backend` and run `verify_installation.py`. |
| **Ollama not reachable** | Ollama service not running or model not pulled | Launch Ollama and run `ollama pull qwen2.5:3b`. |
