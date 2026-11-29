# Model Compatibility Report (RTX 4090 Laptop 16 GB VRAM / 16 GB RAM)

All repositories and hardware specs were verified against their official GitHub documentation as of November 2026:

| Model | Role | Isolated Env | Python | Min / Rec VRAM | 16 GB RTX 4090 Laptop Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **[ACE-Step 1.5 Turbo (2B)](https://github.com/ace-step/ACE-Step-1.5)** | Default Song & Instrumental | `env_ace_step` | 3.11 | 4 GB / 8 GB | **Optimal** (BF16, <10s/song) |
| **[ACE-Step 1.5 XL (4B)](https://github.com/ace-step/ACE-Step-1.5)** | High-Quality Song (Full mode) | `env_ace_step` | 3.11 | 12 GB / 20 GB | **Supported** (with CPU offload + quantization) |
| **[HeartMuLa 3B](https://github.com/HeartMuLa/heartlib)** | Optional Song Generator | `env_heartmula` | 3.11 | 12 GB / 16 GB | **Supported** (with `--lazy_load true`) |
| **[YuE2](https://github.com/multimodal-art-projection/YuE)** | Experimental Song Generator | `env_yue` | 3.12 | 24 GB / 24 GB | **Not Recommended on 16 GB Windows** (Linux 24 GB primary) |
| **[Chatterbox Multilingual V3 / Turbo / Nano](https://github.com/resemble-ai/chatterbox)** | Default Voice Cloning & TTS | `env_chatterbox` | 3.11 | 4 GB / 6 GB (Nano: CPU) | **Optimal** (Hindi + English + paralinguistic tags) |
| **[OpenVoice V2](https://github.com/myshell-ai/OpenVoice)** | Optional Commercial TTS | `env_openvoice` | 3.10 | 2 GB / 4 GB | **Supported** (EN/ES/FR/ZH/JA/KO; no native Hindi) |
| **[F5-TTS](https://github.com/SWivid/F5-TTS)** | Optional Trainable TTS | `env_f5_tts` | 3.11 | 4 GB / 8 GB | **Supported** (Non-Commercial weights warning) |
| **[RVC v2 (RMVPE)](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI)** | Default Singing VC & Training | `env_rvc` | 3.11 | 4 GB / 8 GB | **Optimal** (48 kHz singing training & conversion) |
| **[Demucs v4 (htdemucs)](https://github.com/facebookresearch/demucs)** | Vocal & 4-Stem Separation | `env_demucs` | 3.11 | 2 GB / 4 GB | **Optimal** |
| **[Faster-Whisper](https://github.com/SYSTRAN/faster-whisper)** | Transcription & SRT | `env_whisper` | 3.11 | 2 GB / 4 GB | **Optimal** (CUDA 12 / CPU int8 fallback) |
| **[Ollama (Qwen 2.5 3B)](https://github.com/ollama/ollama)** | Lyrics & Script LLM | System service | N/A | 3 GB / 4 GB | **Optimal** (auto-unloaded via `keep_alive=0`) |
| **[AudioCraft / MusicGen](https://github.com/facebookresearch/audiocraft)** | Optional Instrumental | `env_audiocraft` | 3.10 | 6 GB / 8 GB | **Supported** (Non-Commercial weights warning) |
