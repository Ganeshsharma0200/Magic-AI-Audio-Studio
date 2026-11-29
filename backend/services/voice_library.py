"""Persistent Voice Cloning Library service (CRUD, preprocessing, import/export ZIP, duplicate)."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import DIRS, sanitize_filename
from backend.database.db import Database, db, new_id, utc_now
from engines.mastering.engine import preprocess_voice_sample


class VoiceLibraryService:
    def __init__(self, database: Optional[Database] = None) -> None:
        self.db = database or db

    def create_profile(
        self,
        name: str,
        original_audio_path: Path,
        voice_type: str = "both",
        preferred_language: str = "hi",
        description: str = "",
        authorization_confirmed: bool = False,
        authorization_note: str = "",
        speech_model_id: str = "chatterbox_multilingual",
        singing_model_id: str = "rvc_v2",
        pitch_shift: int = 0,
        f0_method: str = "rmvpe",
        generation_settings: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not authorization_confirmed:
            raise ValueError("Voice ownership or explicit speaker authorization must be confirmed before creating a voice profile.")
        src = Path(original_audio_path)
        if not src.exists():
            raise FileNotFoundError(f"Uploaded voice recording not found: {src}")

        voice_id = new_id("voice")
        profile_dir = DIRS["voice_library"] / voice_id
        profile_dir.mkdir(parents=True, exist_ok=True)

        # Preserve unmodified original recording
        orig_dest = profile_dir / f"original_{sanitize_filename(src.name)}"
        shutil.copy2(src, orig_dest)

        # Run real preprocessing pipeline (mono 24kHz, highpass, denoise, silence trim, loudnorm)
        prep = preprocess_voice_sample(orig_dest, profile_dir, sample_rate=24000)

        now = utc_now()
        gen_cfg = generation_settings or {"exaggeration": 0.5, "cfg_weight": 0.5, "index_rate": 0.75}
        compat = {
            "speech": ["chatterbox_multilingual", "chatterbox_nano", "openvoice_v2", "f5_tts"],
            "singing": ["rvc_v2"],
            "requires_rvc_training_for_singing": True,
        }

        self.db.execute(
            """
            INSERT INTO voice_profiles (
                id, name, description, voice_type, preferred_language,
                original_audio_path, processed_audio_path, embedding_path,
                speech_model_id, singing_model_id, checkpoint_path, feature_index_path,
                pitch_shift, f0_method, generation_settings_json, compatibility_json,
                quality_report_json, authorization_confirmed, authorization_note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, '', '', ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                voice_id,
                name.strip(),
                description.strip(),
                voice_type if voice_type in {"speech", "singing", "both"} else "both",
                preferred_language,
                str(orig_dest),
                prep["processed_path"],
                speech_model_id,
                singing_model_id,
                int(pitch_shift),
                f0_method,
                json.dumps(gen_cfg),
                json.dumps(compat),
                json.dumps(prep),
                authorization_note,
                now,
                now,
            ),
        )
        return self.get_profile(voice_id) or {"id": voice_id}

    def list_profiles(self, voice_type: Optional[str] = None, search: str = "") -> List[Dict[str, Any]]:
        query = "SELECT * FROM voice_profiles WHERE 1=1"
        params: List[Any] = []
        if voice_type in {"speech", "singing", "both"}:
            query += " AND (voice_type = ? OR voice_type = 'both')"
            params.append(voice_type)
        if search.strip():
            query += " AND (name LIKE ? OR description LIKE ?)"
            pat = f"%{search.strip()}%"
            params.extend([pat, pat])
        query += " ORDER BY created_at DESC"
        rows = self.db.fetch_all(query, tuple(params))
        return [self._hydrate(r) for r in rows]

    def get_profile(self, voice_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.fetch_one("SELECT * FROM voice_profiles WHERE id = ?", (voice_id,))
        return self._hydrate(row) if row else None

    def update_profile(self, voice_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        existing = self.get_profile(voice_id)
        if not existing:
            raise KeyError(f"Voice profile '{voice_id}' not found.")
        allowed = {
            "name", "description", "voice_type", "preferred_language",
            "speech_model_id", "singing_model_id", "checkpoint_path",
            "feature_index_path", "pitch_shift", "f0_method",
        }
        sets = []
        params: List[Any] = []
        for k, v in updates.items():
            if k in allowed:
                sets.append(f"{k} = ?")
                params.append(v)
        if "generation_settings" in updates:
            sets.append("generation_settings_json = ?")
            params.append(json.dumps(updates["generation_settings"]))
        if sets:
            sets.append("updated_at = ?")
            params.append(utc_now())
            params.append(voice_id)
            self.db.execute(f"UPDATE voice_profiles SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self.get_profile(voice_id) or existing

    def attach_trained_checkpoint(self, voice_id: str, checkpoint_path: Path, feature_index_path: Optional[Path] = None) -> Dict[str, Any]:
        profile = self.get_profile(voice_id)
        if not profile:
            raise KeyError(f"Voice profile '{voice_id}' not found.")
        profile_dir = DIRS["voice_library"] / voice_id
        profile_dir.mkdir(parents=True, exist_ok=True)
        ckpt_dest = profile_dir / sanitize_filename(checkpoint_path.name)
        if checkpoint_path.resolve() != ckpt_dest.resolve():
            shutil.copy2(checkpoint_path, ckpt_dest)
        idx_dest_str = ""
        if feature_index_path and feature_index_path.exists():
            idx_dest = profile_dir / sanitize_filename(feature_index_path.name)
            if feature_index_path.resolve() != idx_dest.resolve():
                shutil.copy2(feature_index_path, idx_dest)
            idx_dest_str = str(idx_dest)
        return self.update_profile(voice_id, {"checkpoint_path": str(ckpt_dest), "feature_index_path": idx_dest_str})

    def duplicate_profile(self, voice_id: str) -> Dict[str, Any]:
        orig = self.get_profile(voice_id)
        if not orig:
            raise KeyError(f"Voice profile '{voice_id}' not found.")
        new_vid = new_id("voice")
        src_dir = DIRS["voice_library"] / voice_id
        dst_dir = DIRS["voice_library"] / new_vid
        if src_dir.exists():
            shutil.copytree(src_dir, dst_dir)
        else:
            dst_dir.mkdir(parents=True, exist_ok=True)

        def remap(p: str) -> str:
            if not p:
                return ""
            return str(dst_dir / Path(p).name)

        now = utc_now()
        self.db.execute(
            """
            INSERT INTO voice_profiles (
                id, name, description, voice_type, preferred_language,
                original_audio_path, processed_audio_path, embedding_path,
                speech_model_id, singing_model_id, checkpoint_path, feature_index_path,
                pitch_shift, f0_method, generation_settings_json, compatibility_json,
                quality_report_json, authorization_confirmed, authorization_note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_vid,
                f"{orig['name']} (Copy)",
                orig["description"],
                orig["voice_type"],
                orig["preferred_language"],
                remap(orig["original_audio_path"]),
                remap(orig["processed_audio_path"]),
                remap(orig.get("embedding_path", "")),
                orig["speech_model_id"],
                orig["singing_model_id"],
                remap(orig.get("checkpoint_path", "")),
                remap(orig.get("feature_index_path", "")),
                orig["pitch_shift"],
                orig["f0_method"],
                json.dumps(orig["generation_settings"]),
                json.dumps(orig["compatibility"]),
                json.dumps(orig["quality_report"]),
                1 if orig["authorization_confirmed"] else 0,
                orig.get("authorization_note", ""),
                now,
                now,
            ),
        )
        return self.get_profile(new_vid) or {"id": new_vid}

    def delete_profile(self, voice_id: str) -> bool:
        profile_dir = DIRS["voice_library"] / voice_id
        if profile_dir.exists():
            shutil.rmtree(profile_dir, ignore_errors=True)
        return self.db.execute("DELETE FROM voice_profiles WHERE id = ?", (voice_id,)) > 0

    def export_profile_zip(self, voice_id: str) -> Path:
        prof = self.get_profile(voice_id)
        if not prof:
            raise KeyError(f"Voice profile '{voice_id}' not found.")
        profile_dir = DIRS["voice_library"] / voice_id
        zip_path = DIRS["outputs"] / f"voice_profile_{sanitize_filename(prof['name'])}_{voice_id}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("profile.json", json.dumps(prof, indent=2, ensure_ascii=False))
            if profile_dir.exists():
                for f in profile_dir.iterdir():
                    if f.is_file():
                        zf.write(f, arcname=f"files/{f.name}")
        return zip_path

    def import_profile_zip(self, zip_path: Path) -> Dict[str, Any]:
        """Safely extract an exported voice profile archive (prevents zip-slip path traversal)."""
        new_vid = new_id("voice")
        dst_dir = DIRS["voice_library"] / new_vid
        dst_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            if "profile.json" not in zf.namelist():
                raise ValueError("Invalid voice profile archive: missing profile.json")
            meta = json.loads(zf.read("profile.json").decode("utf-8"))
            for member in zf.infolist():
                if member.filename.startswith("files/") and not member.is_dir():
                    safe_name = sanitize_filename(Path(member.filename).name)
                    out_file = dst_dir / safe_name
                    with zf.open(member, "r") as src_f, open(out_file, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)

        orig_name = Path(meta.get("original_audio_path", "")).name
        proc_name = Path(meta.get("processed_audio_path", "")).name
        ckpt_name = Path(meta.get("checkpoint_path", "")).name
        idx_name = Path(meta.get("feature_index_path", "")).name

        now = utc_now()
        self.db.execute(
            """
            INSERT INTO voice_profiles (
                id, name, description, voice_type, preferred_language,
                original_audio_path, processed_audio_path, embedding_path,
                speech_model_id, singing_model_id, checkpoint_path, feature_index_path,
                pitch_shift, f0_method, generation_settings_json, compatibility_json,
                quality_report_json, authorization_confirmed, authorization_note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_vid,
                meta.get("name", "Imported Voice"),
                meta.get("description", ""),
                meta.get("voice_type", "both"),
                meta.get("preferred_language", "hi"),
                str(dst_dir / sanitize_filename(orig_name)) if orig_name else "",
                str(dst_dir / sanitize_filename(proc_name)) if proc_name else "",
                meta.get("speech_model_id", "chatterbox_multilingual"),
                meta.get("singing_model_id", "rvc_v2"),
                str(dst_dir / sanitize_filename(ckpt_name)) if ckpt_name else "",
                str(dst_dir / sanitize_filename(idx_name)) if idx_name else "",
                int(meta.get("pitch_shift", 0)),
                meta.get("f0_method", "rmvpe"),
                json.dumps(meta.get("generation_settings", {})),
                json.dumps(meta.get("compatibility", {})),
                json.dumps(meta.get("quality_report", {})),
                1 if meta.get("authorization_confirmed", True) else 0,
                meta.get("authorization_note", "Imported profile"),
                now,
                now,
            ),
        )
        return self.get_profile(new_vid) or {"id": new_vid}

    @staticmethod
    def _hydrate(row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        out["authorization_confirmed"] = bool(row.get("authorization_confirmed"))
        out["generation_settings"] = json.loads(row.get("generation_settings_json") or "{}")
        out["compatibility"] = json.loads(row.get("compatibility_json") or "{}")
        out["quality_report"] = json.loads(row.get("quality_report_json") or "{}")
        out["has_singing_checkpoint"] = bool(row.get("checkpoint_path") and Path(row["checkpoint_path"]).exists())
        return out


voice_library_service = VoiceLibraryService()
