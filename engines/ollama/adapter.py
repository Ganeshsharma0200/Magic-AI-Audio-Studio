"""Ollama local LLM adapter for lyrics, song structures, scripts, translation, and prompt enhancement."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import requests

from backend.config import load_settings
from engines.base import BaseEngine, EngineNotInstalledError

logger = logging.getLogger("magic_audio.engines.ollama")


class OllamaEngine(BaseEngine):
    model_id = "ollama_qwen25_3b"
    venv_name = "system_ollama"
    supported_controls = ["model", "language", "genre", "mood", "structure", "temperature", "unload_after"]

    def _base_url(self) -> str:
        return load_settings().get("ollama_base_url", "http://127.0.0.1:11434").rstrip("/")

    def is_venv_ready(self) -> bool:
        try:
            r = requests.get(f"{self._base_url()}/api/tags", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    def is_weights_ready(self) -> bool:
        return len(self.list_local_models()) > 0

    def list_local_models(self) -> List[str]:
        try:
            r = requests.get(f"{self._base_url()}/api/tags", timeout=3)
            if r.status_code == 200:
                return [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
        except Exception:
            pass
        return []

    def unload(self, model_name: Optional[str] = None) -> None:
        target = model_name or load_settings().get("default_llm_model", "qwen2.5:3b")
        try:
            requests.post(
                f"{self._base_url()}/api/generate",
                json={"model": target, "prompt": "", "keep_alive": 0},
                timeout=3,
            )
        except Exception:
            pass

    def _chat(self, system_prompt: str, user_prompt: str, model: Optional[str] = None, unload_after: bool = True) -> str:
        if not self.is_venv_ready():
            raise EngineNotInstalledError(
                "Ollama server is not reachable at http://127.0.0.1:11434. Install Ollama (https://ollama.com) and run `ollama pull qwen2.5:3b`."
            )
        chosen = model or load_settings().get("default_llm_model", "qwen2.5:3b")
        resp = requests.post(
            f"{self._base_url()}/api/chat",
            json={
                "model": chosen,
                "stream": False,
                "keep_alive": 0 if unload_after else "5m",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=180,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return str(data.get("message", {}).get("content", "")).strip()

    def generate_lyrics(
        self,
        topic: str,
        language: str = "Hindi",
        genre: str = "Romantic",
        mood: str = "Emotional",
        sections: Optional[List[str]] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        sec_list = sections or ["Intro", "Verse 1", "Pre-Chorus", "Chorus", "Verse 2", "Bridge", "Chorus", "Outro"]
        system = (
            "You are a professional lyricist and music producer. Return ONLY valid JSON with keys: "
            "'title', 'style_prompt', 'bpm', 'musical_key', 'lyrics'. "
            "Format lyrics using [Intro], [Verse 1], [Pre-Chorus], [Chorus], [Bridge], [Outro] tags."
        )
        user = (
            f"Write an original {genre} song in {language} with a {mood} mood.\n"
            f"Theme/Request: {topic}\n"
            f"Required structure: {', '.join(sec_list)}\n"
            "Ensure original lyrics with natural rhyme and rhythm."
        )
        raw = self._chat(system, user, model=model, unload_after=True)
        try:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end > start:
                parsed = json.loads(raw[start : end + 1])
                return {
                    "title": parsed.get("title", "Untitled Song"),
                    "style_prompt": parsed.get("style_prompt", f"{genre}, {mood}, {language}"),
                    "bpm": parsed.get("bpm"),
                    "musical_key": parsed.get("musical_key", ""),
                    "lyrics": parsed.get("lyrics", raw),
                }
        except Exception:
            pass
        return {
            "title": f"{genre} {mood} Song",
            "style_prompt": f"{genre}, {mood}, {language} vocals",
            "bpm": None,
            "musical_key": "",
            "lyrics": raw,
        }

    def translate_text(self, text: str, source_language: str, target_language: str, model: Optional[str] = None) -> str:
        system = "You are a precise dubbing translator. Preserve natural spoken cadence and approximate duration. Return ONLY the translated text."
        user = f"Translate from {source_language} to {target_language}:\n\n{text}"
        return self._chat(system, user, model=model, unload_after=True)

    def enhance_prompt(self, prompt: str, model: Optional[str] = None) -> str:
        system = "You are a music production prompt engineer. Expand the user's brief music idea into a concise, rich style prompt listing genre, mood, vocal timbre, instruments, tempo, and production feel. Return only the enhanced prompt."
        return self._chat(system, prompt, model=model, unload_after=True)


ollama_engine = OllamaEngine()
