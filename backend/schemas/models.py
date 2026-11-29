"""Pydantic request and response schemas for Magic AI Audio Studio API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = ""
    project_type: str = "song"


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    archived: Optional[bool] = None


class SongGenerateRequest(BaseModel):
    mode: str = "simple"
    prompt: str = ""
    title: str = "Untitled Song"
    lyrics: str = ""
    style_prompt: str = ""
    genre: str = "Bollywood Romantic"
    mood: str = "Emotional"
    language: str = "hi"
    vocal_type: str = "male"
    voice_profile_id: Optional[str] = None
    duration_sec: float = Field(default=60.0, ge=10.0, le=600.0)
    bpm: Optional[int] = None
    musical_key: str = ""
    instruments: str = ""
    seed: Optional[int] = None
    infer_steps: int = Field(default=8, ge=1, le=100)
    guidance_scale: float = Field(default=7.0, ge=1.0, le=20.0)
    model_id: str = "ace_step_1_5"
    instrumental_only: bool = False
    lora_path: str = ""
    lora_weight: float = 1.0
    output_format: str = "wav"
    project_id: Optional[str] = None
    enqueue: bool = True


class LyricsGenerateRequest(BaseModel):
    topic: str = Field(..., min_length=2)
    language: str = "Hindi"
    genre: str = "Romantic"
    mood: str = "Emotional"
    sections: Optional[List[str]] = None
    model: Optional[str] = None


class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1)
    source_language: str = "auto"
    target_language: str = "Hindi"
    model: Optional[str] = None


class VoiceoverRequest(BaseModel):
    title: str = "Voiceover"
    text: str = Field(..., min_length=1)
    voice_profile_id: str
    language: str = "hi"
    exaggeration: float = Field(default=0.5, ge=0.0, le=2.0)
    cfg_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch_semitones: float = Field(default=0.0, ge=-12.0, le=12.0)
    variant: str = "multilingual"
    engine_id: str = "chatterbox_multilingual"
    allow_noncommercial_override: bool = False
    enqueue: bool = True


class VoiceProfileUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    voice_type: Optional[str] = None
    preferred_language: Optional[str] = None
    pitch_shift: Optional[int] = None
    f0_method: Optional[str] = None
    generation_settings: Optional[Dict[str, Any]] = None


class AudioEditRequest(BaseModel):
    source_audio_path: str
    operations: Dict[str, Any] = Field(default_factory=dict)


class AudioExportRequest(BaseModel):
    source_audio_path: str
    output_format: str = "mp3"
    bitrate: str = "320k"


class SeparateRequest(BaseModel):
    input_audio_path: str
    model_variant: str = "htdemucs"
    two_stems: Optional[str] = None
    output_format: str = "wav"
    enqueue: bool = True


class CoverSongRequest(BaseModel):
    input_audio_path: str
    voice_profile_id: str
    pitch_shift: int = 0
    f0_method: str = "rmvpe"
    mastering_preset: str = "music_streaming"
    enqueue: bool = True


class DubbingRequest(BaseModel):
    input_media_path: str
    target_language: str = "Hindi"
    voice_profile_id: str
    preserve_background: bool = True
    generate_srt: bool = True
    enqueue: bool = True


class LyricsVideoRequest(BaseModel):
    audio_path: str
    lyrics: str = ""
    title: str = "Magic AI Audio Studio"
    artist: str = ""
    watermark: str = ""
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    background_path: Optional[str] = None
    bg_color: str = "#0F172A"
    text_color: str = "#F8FAFC"
    highlight_color: str = "#38BDF8"
    waveform_color: str = "#38BDF8"
    font_name: str = "DejaVu Sans"
    show_waveform: bool = True


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    category: str = "singing_voice"
    license: str = "User Authorized"
    provenance: str = "Local Upload"


class TrainingCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    category: str
    dataset_id: str
    voice_profile_id: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)


class BatchJobsRequest(BaseModel):
    jobs: List[Dict[str, Any]] = Field(..., min_items=1)


class DownloadEnqueueRequest(BaseModel):
    model_id: str
    source_url: str
    target_filename: str
    expected_sha256: str = ""


class SettingsUpdateRequest(BaseModel):
    updates: Dict[str, Any]
