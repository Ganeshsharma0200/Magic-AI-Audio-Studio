"""Isolated venv worker for Faster-Whisper transcription (runs inside environments/env_whisper)."""

from __future__ import annotations

import json
import sys


def emit_progress(stage: str, pct: float, message: str) -> None:
    print(f"PROGRESS:{json.dumps({'stage': stage, 'progress_pct': pct, 'message': message})}", file=sys.stderr, flush=True)


def main() -> None:
    payload = json.loads(sys.stdin.read())
    emit_progress("loading_model", 15.0, f"Loading faster-whisper ({payload['model_size']}) on {payload['device']}...")
    from faster_whisper import WhisperModel  # type: ignore

    device = payload.get("device", "cuda")
    compute_type = payload.get("compute_type", "float16" if device == "cuda" else "int8")
    try:
        model = WhisperModel(
            payload["model_size"],
            device=device,
            compute_type=compute_type,
            download_root=payload.get("download_root"),
        )
    except Exception:
        # Automatic CPU int8 fallback if CUDA/cuDNN mismatch occurs
        model = WhisperModel(
            payload["model_size"],
            device="cpu",
            compute_type="int8",
            download_root=payload.get("download_root"),
        )

    emit_progress("transcribing", 45.0, "Transcribing audio and extracting timestamps...")
    segments_iter, info = model.transcribe(
        payload["input_audio_path"],
        language=payload.get("language"),
        beam_size=int(payload.get("beam_size", 5)),
        word_timestamps=bool(payload.get("word_timestamps", True)),
    )

    segments = []
    full_text_parts = []
    for seg in segments_iter:
        words = []
        if seg.words:
            for w in seg.words:
                words.append({"word": w.word, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
        segments.append(
            {
                "id": seg.id,
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": seg.text.strip(),
                "words": words,
            }
        )
        full_text_parts.append(seg.text.strip())

    emit_progress("completed", 100.0, "Transcription complete.")
    print(
        json.dumps(
            {
                "language": info.language,
                "language_probability": round(float(info.language_probability), 4),
                "duration_sec": round(float(info.duration), 3),
                "text": " ".join(full_text_parts),
                "segments": segments,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
