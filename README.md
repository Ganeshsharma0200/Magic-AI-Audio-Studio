# Magic AI Audio Studio V1.0

A local-first, open-source AI music generation, persistent voice cloning, singing voice conversion, AI dubbing, audio editing/mastering, and lyrics video studio — optimized for **Windows 10/11 64-bit** with **NVIDIA RTX 4090 Laptop GPU (16 GB VRAM)** and **16 GB System RAM**.

## Key Capabilities
- **AI Song & Instrumental Generation**: Powered by [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) (MIT License) with optional [HeartMuLa 3B](https://github.com/HeartMuLa/heartlib) (Apache-2.0) and [YuE2](https://github.com/multimodal-art-projection/YuE) adapters.
- **Persistent Voice Cloning & Voice Library**: Powered by [Chatterbox Multilingual V3 / Turbo / Nano](https://github.com/resemble-ai/chatterbox) (MIT License) with automated audio preprocessing (preserving original recordings), SQLite persistence across restarts, and ZIP import/export.
- **Singing Voice Conversion & Custom Voice Training**: Powered by [RVC v2](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI) (MIT License, RMVPE F0 extraction) + [Demucs v4](https://github.com/facebookresearch/demucs) (MIT License) for the 9-step custom-singer pipeline.
- **Transcription, Subtitles & AI Dubbing**: Powered by [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) (MIT License) and [Ollama](https://github.com/ollama/ollama) (MIT License, auto-unloaded via `keep_alive=0` before GPU audio jobs).
- **Audio Editor, Mastering & Lyrics Video Generator**: Real FFmpeg + SciPy/NumPy non-destructive audio editing, 8 mastering presets (YouTube, Podcast, Music Streaming, Voiceover, Bhajan, Rap, Cinematic, Custom), WAV/MP3/FLAC export, and animated 16:9 / 9:16 / 1:1 MP4 lyrics videos.
- **Persistent Batch Queue & Resumable Download Manager**: SQLite-backed job queue with crash/restart recovery, single-GPU serialization, HTTP Range resume, and SHA-256 checksum verification.
- **Commercial License Guard**: Blocks Non-Commercial (`CC-BY-NC-4.0`) model weights ([F5-TTS](https://github.com/SWivid/F5-TTS), [AudioCraft/MusicGen](https://github.com/facebookresearch/audiocraft), [YuE2](https://github.com/multimodal-art-projection/YuE)) when Commercial Mode is enabled unless explicitly overridden.

## Quick Start (Windows 10/11)
1. Extract `Magic-AI-Audio-Studio-v1.0.zip`.
2. Double-click **`install.bat`** and select **Recommended Installation** (`[2]`).
3. Wait for isolated Python virtual environments, official repositories, frontend build, and pretrained weights to download and verify.
4. Double-click **`start.bat`** to launch the studio at `http://127.0.0.1:8000`.

## Documentation
- [Installation Guide](docs/INSTALLATION.md)
- [User Manual](docs/USER_MANUAL.md)
- [Troubleshooting Guide](docs/TROUBLESHOOTING.md)
- [Model Compatibility Report](docs/MODEL_COMPATIBILITY_REPORT.md)
- [Actual Test Report](docs/TEST_REPORT.md)
- [Development Status](DEVELOPMENT_STATUS.md)
- [Third-Party Licenses](THIRD_PARTY_LICENSES.md)
