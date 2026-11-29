# Third-Party Licenses & Commercial Usability

Magic AI Audio Studio enforces **Commercial Mode** by default (`config/settings.default.json`), blocking non-commercial pretrained weights unless the user explicitly disables Commercial Mode or confirms an override.

| Component / Model | Official Repository | Code License | Weights License | Commercial Mode Default |
| :--- | :--- | :--- | :--- | :--- |
| **ACE-Step 1.5** | https://github.com/ace-step/ACE-Step-1.5 | MIT | MIT | Allowed |
| **HeartMuLa 3B** | https://github.com/HeartMuLa/heartlib | Apache-2.0 | Apache-2.0 | Allowed |
| **Chatterbox TTS** | https://github.com/resemble-ai/chatterbox | MIT | MIT | Allowed |
| **OpenVoice V2** | https://github.com/myshell-ai/OpenVoice | MIT | MIT | Allowed |
| **RVC v2** | https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI | MIT | MIT | Allowed |
| **Demucs v4** | https://github.com/facebookresearch/demucs | MIT | MIT | Allowed |
| **Faster-Whisper** | https://github.com/SYSTRAN/faster-whisper | MIT | MIT | Allowed |
| **Ollama** | https://github.com/ollama/ollama | MIT | Apache-2.0 (Qwen 2.5 3B) | Allowed |
| **YuE2** (Optional) | https://github.com/multimodal-art-projection/YuE | Apache-2.0 | CC-BY-NC-4.0 (with creator permission) | Blocked unless overridden |
| **F5-TTS** (Optional) | https://github.com/SWivid/F5-TTS | MIT | CC-BY-NC-4.0 | Blocked unless overridden |
| **AudioCraft / MusicGen** (Optional) | https://github.com/facebookresearch/audiocraft | MIT | CC-BY-NC-4.0 | Blocked unless overridden |
| **FFmpeg** | https://github.com/FFmpeg/FFmpeg | LGPL / GPL (per build) | N/A | System binary |

## Authorized Voice & Dataset Policy
Users must confirm voice ownership or explicit written speaker permission before creating a voice profile or training a custom voice model. Do not scrape copyrighted music or unauthorized voice recordings.
