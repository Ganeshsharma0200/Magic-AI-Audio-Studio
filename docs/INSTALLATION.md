# Installation Guide — Magic AI Audio Studio V1.0

## Target Hardware
- **OS**: Windows 10 / 11 (64-bit)
- **GPU**: NVIDIA GeForce RTX 4090 Laptop GPU (16 GB VRAM) — supports any CUDA-capable NVIDIA GPU ≥4 GB VRAM (with automatic CPU offloading) or CPU fallback for audio/video/Whisper/Chatterbox Nano.
- **System RAM**: 16 GB+
- **Disk Space**: ~20–25 GB free for Recommended mode (~45 GB for Full mode).

## One-Click Automated Installation (Windows)
1. Extract `Magic-AI-Audio-Studio-v1.0.zip` to a short path without spaces (e.g., `C:\Magic-AI-Audio-Studio`).
2. Double-click **`install.bat`**.
3. Choose an installation mode:
   - **[1] Minimal**: ACE-Step 1.5, Chatterbox Multilingual, Demucs v4, Faster-Whisper.
   - **[2] Recommended (Default)**: Minimal + RVC v2 (Singing Voice Conversion & Training) + Ollama (`qwen2.5:3b` for lyrics/scripts).
   - **[3] Full**: Recommended + ACE-Step 1.5 XL, HeartMuLa 3B, OpenVoice V2, F5-TTS, AudioCraft/MusicGen.
4. Approve any missing prerequisite prompts (`winget` for Python 3.11, Git, FFmpeg, Node.js LTS, Ollama).
5. Wait for isolated virtual environments (`environments\env_*`), frontend build (`frontend\dist`), model downloads, and `verify_installation.py` to complete.
6. Double-click **`start.bat`** — your browser opens automatically to `http://127.0.0.1:8000`.

## Running Local Acceptance Tests on Your RTX 4090 Laptop
```bat
environments\env_backend\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```
When an NVIDIA GPU is detected, Tests 11 and 12 (ACE-Step Hindi song, English instrumental, Chatterbox 3-script cloning, and RVC conversion) automatically unskip and execute.
