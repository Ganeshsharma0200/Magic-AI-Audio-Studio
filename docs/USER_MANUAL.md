# User Manual — Magic AI Audio Studio V1.0

## 1. Creating a Persistent Voice Profile (Upload Once, Reuse Forever)
1. Open **Voice Cloning** from the left sidebar.
2. Enter a profile name (e.g., *My Custom Singer*), select **Speech & Singing**, and pick your preferred language (`hi` or `en`).
3. Upload a clean 6–30 second authorized recording (`WAV`, `MP3`, `FLAC`, or `M4A`).
4. Check the **voice ownership / authorization confirmation** box and click **Preprocess & Save Voice Profile**.
5. The studio preserves your unmodified original file, runs automatic mono/24 kHz conversion, rumble filtering, spectral denoise, silence trimming, and `-16 LUFS` loudness normalization, and saves the profile to SQLite. It remains available after restarting the app and can be exported/imported as a ZIP from **My Voice Library**.

## 2. Generating Multiple Songs & Scripts with the Same Voice
- **Multiple Scripts (Speech)**: Open **AI Voiceover**, select your saved Voice Profile, paste any long script (auto-chunked and crossfaded), and click **Generate Voiceover**.
- **Multiple Songs (Singing)**: Train an RVC v2 singing checkpoint in **Model Training Studio** (or on Kaggle/Colab using `training/notebooks/`) and attach the `.pth` + `.index` to your Voice Profile. Then select that Voice Profile in **AI Song Generator** — the 9-step pipeline automatically runs ACE-Step 1.5 → Demucs vocal separation → RMVPE pitch extraction → RVC conversion → vocal/instrumental mixing → mastering.

## 3. Audio Editing, Mastering & Lyrics Video Export
- **Audio Editor / Mastering**: Upload or select any track, choose from 8 presets (`youtube`, `podcast`, `music_streaming`, `voiceover`, `bhajan`, `rap`, `cinematic`, `custom`), adjust pitch/tempo/denoise/reverb, and export real **WAV, MP3, or FLAC** files.
- **Lyrics Video Generator**: Select aspect ratio (`16:9`, `9:16`, `1:1`) and resolution (`720p`, `1080p`, `4K`), paste lyrics, and render a synchronized MP4 with animated word highlighting and audio waveform.

## 4. Bulk Generation Queue
Submit multiple songs/voiceovers at once. Jobs persist in SQLite (`projects/magic_audio_studio.db`), run one heavy GPU job at a time to protect your 16 GB VRAM, automatically recover if the PC restarts, and export all completed files as a ZIP archive.
