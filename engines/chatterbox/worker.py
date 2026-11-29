"""Isolated venv worker for Chatterbox TTS voice cloning (runs inside environments/env_chatterbox)."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def emit_progress(stage: str, pct: float, message: str) -> None:
    print(f"PROGRESS:{json.dumps({'stage': stage, 'progress_pct': pct, 'message': message})}", file=sys.stderr, flush=True)


def main() -> None:
    payload = json.loads(sys.stdin.read())
    import torch  # type: ignore
    import torchaudio  # type: ignore

    device = payload.get("device", "cuda")
    if device == "cuda" and not torch.cuda.is_available():
        device = "cpu"

    variant = payload.get("variant", "multilingual")
    emit_progress("loading_model", 15.0, f"Loading Chatterbox ({variant}) on {device}...")

    if variant == "nano":
        from chatterbox.tts_turbo import ChatterboxTurboTTS  # type: ignore
        model = ChatterboxTurboTTS.from_pretrained(device=device, nano=True)
    elif variant == "turbo":
        from chatterbox.tts_turbo import ChatterboxTurboTTS  # type: ignore
        model = ChatterboxTurboTTS.from_pretrained(device=device)
    else:
        try:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS  # type: ignore
            model = ChatterboxMultilingualTTS.from_pretrained(device=device)
        except ImportError:
            from chatterbox.tts import ChatterboxTTS  # type: ignore
            model = ChatterboxTTS.from_pretrained(device=device)

    chunks = payload["chunks"]
    ref_audio = payload["reference_audio_path"]
    lang = payload.get("language", "en")
    exag = float(payload.get("exaggeration", 0.5))
    cfg = float(payload.get("cfg_weight", 0.5))
    seg_dir = Path(payload["segment_dir"])
    seg_dir.mkdir(parents=True, exist_ok=True)

    segment_paths = []
    total = max(1, len(chunks))
    for idx, chunk in enumerate(chunks, start=1):
        pct = 20.0 + (idx / total) * 70.0
        emit_progress("synthesizing", round(pct, 1), f"Synthesizing segment {idx}/{total}...")
        gen_kwargs = {"audio_prompt_path": ref_audio}
        if variant == "multilingual":
            gen_kwargs["language_id"] = lang
            gen_kwargs["exaggeration"] = exag
            gen_kwargs["cfg_weight"] = cfg
        wav = model.generate(chunk, **gen_kwargs)
        out_seg = seg_dir / f"seg_{idx:04d}.wav"
        torchaudio.save(str(out_seg), wav.cpu(), model.sr)
        segment_paths.append(str(out_seg))

    emit_progress("completed", 95.0, "All speech segments synthesized.")
    print(json.dumps({"segment_paths": segment_paths, "sample_rate": int(model.sr)}))


if __name__ == "__main__":
    main()
