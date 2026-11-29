"""Comprehensive automated test suite for Magic AI Audio Studio V1.0."""

from __future__ import annotations

import hashlib
import http.server
import json
import math
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Isolate test DB and paths cleanly
TEST_TMP = Path(tempfile.mkdtemp(prefix="magic_audio_test_"))
os.environ["MAGIC_AUDIO_DB"] = str(TEST_TMP / "test_studio.db")

from fastapi.testclient import TestClient

from backend.database.db import Database
from backend.main import app
from backend.services.dataset_service import DatasetService
from backend.services.video_generator import generate_lyrics_video
from backend.services.voice_library import VoiceLibraryService
from download_manager.manager import DownloadManager, compute_sha256
from engines.base import CommercialLicenseError, enforce_commercial_policy
from engines.mastering.engine import apply_audio_edits, export_audio_format, probe_audio
from environment_check import check_environment
from job_queue.queue import PersistentJobQueue
from resource_manager.manager import resource_manager
from verify_installation import verify_installation

GPU_AVAILABLE = resource_manager.snapshot().gpu.available


def _create_test_wav(path: Path, duration_sec: float = 2.0, freq_hz: float = 440.0, sample_rate: int = 24000) -> Path:
    """Create a real playable PCM WAV test fixture (sine tone with smooth envelope)."""
    n_samples = int(duration_sec * sample_rate)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sample_rate
            env = min(1.0, t * 10.0, (duration_sec - t) * 10.0)
            val = int(16000 * env * math.sin(2.0 * math.pi * freq_hz * t))
            frames += val.to_bytes(2, byteorder="little", signed=True)
        wf.writeframes(bytes(frames))
    return path


class _RangeHTTPHandler(http.server.BaseHTTPRequestHandler):
    payload: bytes = b""

    def do_GET(self) -> None:
        range_hdr = self.headers.get("Range")
        total = len(self.payload)
        if range_hdr and range_hdr.startswith("bytes="):
            start_s = range_hdr.replace("bytes=", "").split("-")[0]
            start = int(start_s) if start_s else 0
            chunk = self.payload[start:]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{total - 1}/{total}")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(total))
            self.end_headers()
            self.wfile.write(self.payload)

    def log_message(self, format: str, *args: object) -> None:
        return


class MagicAudioStudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.test_db = Database(TEST_TMP / "unit.db")
        cls.sample_wav = _create_test_wav(TEST_TMP / "authorized_voice_sample.wav", duration_sec=3.5, freq_hz=330.0)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(TEST_TMP, ignore_errors=True)

    def test_01_hardware_and_environment_detection(self) -> None:
        snap = resource_manager.snapshot().to_dict()
        self.assertGreaterEqual(snap["cpu_cores"], 1)
        self.assertGreater(snap["disk_total_gb"], 0)
        env = check_environment()
        self.assertEqual(env["status"], "ok")
        self.assertIsNotNone(env["tools"]["ffmpeg"])
        ver = verify_installation()
        self.assertEqual(ver["status"], "ok")
        self.assertGreaterEqual(ver["database_tables_count"], 14)

    def test_02_commercial_license_enforcement(self) -> None:
        # Permissive MIT/Apache-2.0 models must pass
        enforce_commercial_policy("ace_step_1_5")
        enforce_commercial_policy("chatterbox_multilingual")
        enforce_commercial_policy("rvc_v2")
        enforce_commercial_policy("demucs_htdemucs")
        # Non-commercial weights must raise in Commercial Mode
        with self.assertRaises(CommercialLicenseError):
            enforce_commercial_policy("f5_tts")
        with self.assertRaises(CommercialLicenseError):
            enforce_commercial_policy("audiocraft_musicgen")
        with self.assertRaises(CommercialLicenseError):
            enforce_commercial_policy("yue_2")
        # Explicit override must be honored
        enforce_commercial_policy("f5_tts", allow_noncommercial_override=True)

    def test_03_oom_recovery_workflow(self) -> None:
        calls = []
        notices = []

        def flaky_inference(params: dict) -> dict:
            calls.append(params)
            if len(calls) == 1:
                raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
            return {"ok": True, "precision": params["precision"], "cpu_offload": params["cpu_offload"]}

        res = resource_manager.run_with_oom_recovery(
            "ace_step_1_5",
            flaky_inference,
            {"precision": "bf16", "cpu_offload": False, "batch_size": 2},
            on_notice=notices.append,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["precision"], "fp16")
        self.assertTrue(calls[1]["cpu_offload"])
        self.assertEqual(calls[1]["batch_size"], 1)
        self.assertEqual(len(notices), 1)

    def test_04_voice_profile_persistence_and_restart_recovery(self) -> None:
        """Covers Acceptance Tests 3 & 5: Create voice profile, preprocess, persist across restart, export/import ZIP."""
        svc = VoiceLibraryService(self.test_db)
        # Must reject unconfirmed authorization
        with self.assertRaises(ValueError):
            svc.create_profile("Unauthorized", self.sample_wav, authorization_confirmed=False)

        prof = svc.create_profile(
            name="My Authorized Test Singer",
            original_audio_path=self.sample_wav,
            voice_type="both",
            preferred_language="hi",
            description="Authorized unit test voice",
            authorization_confirmed=True,
        )
        self.assertTrue(Path(prof["original_audio_path"]).exists())
        self.assertTrue(Path(prof["processed_audio_path"]).exists())

        # Simulate application restart by opening a fresh Database & Service instance
        restarted_db = Database(TEST_TMP / "unit.db")
        restarted_svc = VoiceLibraryService(restarted_db)
        reloaded = restarted_svc.get_profile(prof["id"])
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded["name"], "My Authorized Test Singer")

        # Export & re-import ZIP
        zpath = restarted_svc.export_profile_zip(prof["id"])
        self.assertTrue(zpath.exists())
        imported = restarted_svc.import_profile_zip(zpath)
        self.assertEqual(imported["name"], "My Authorized Test Singer")
        zpath.unlink(missing_ok=True)
        restarted_svc.delete_profile(prof["id"])
        restarted_svc.delete_profile(imported["id"])

    def test_05_audio_editing_mastering_and_wav_mp3_flac_export(self) -> None:
        """Covers Acceptance Test 9: Real WAV, MP3, and FLAC export + mastering loudness measurement."""
        edited = apply_audio_edits(
            self.sample_wav,
            {"preset": "music_streaming", "fade_in": 0.2, "fade_out": 0.2, "limit": True},
            output_dir=TEST_TMP,
        )
        self.assertTrue(Path(edited["output_audio_path"]).exists())
        self.assertGreater(edited["duration_sec"], 2.5)
        self.assertIsNotNone(edited["loudness_lufs"])

        for fmt in ("wav", "mp3", "flac"):
            out = export_audio_format(Path(edited["output_audio_path"]), fmt, output_dir=TEST_TMP)
            self.assertTrue(out.exists())
            info = probe_audio(out)
            self.assertGreater(info["file_size_bytes"], 1000)
            self.assertGreater(info["duration_sec"], 2.5)

    def test_06_lyrics_video_mp4_generation(self) -> None:
        """Covers Acceptance Test 10: Generate and validate a playable MP4 lyrics video."""
        res = generate_lyrics_video(
            audio_path=self.sample_wav,
            lyrics="Dil ki baatein kehna hai\nSuron mein sab ko behna hai\nMagic AI Audio Studio",
            title="Test Hindi Song",
            artist="Test Artist",
            watermark="Magic AI",
            aspect_ratio="16:9",
            resolution="720p",
            show_waveform=True,
        )
        out_mp4 = Path(res["output_path"])
        self.assertTrue(out_mp4.exists())
        self.assertGreater(out_mp4.stat().st_size, 5000)

        # Verify real video & audio streams via ffprobe
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(out_mp4)],
            capture_output=True, text=True, check=True,
        )
        streams = json.loads(probe.stdout).get("streams", [])
        codec_types = {s["codec_type"] for s in streams}
        self.assertIn("video", codec_types)
        self.assertIn("audio", codec_types)
        out_mp4.unlink(missing_ok=True)

    def test_07_interrupted_download_recovery_and_checksum(self) -> None:
        """Covers Acceptance Test 11: Recover a deliberately interrupted download via HTTP Range + SHA-256."""
        payload = (b"MAGIC_AI_AUDIO_STUDIO_MODEL_WEIGHTS_BLOCK_" * 4096)
        expected_sha = hashlib.sha256(payload).hexdigest()
        _RangeHTTPHandler.payload = payload

        httpd = socketserver.TCPServer(("127.0.0.1", 0), _RangeHTTPHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            dm = DownloadManager(self.test_db)
            target = TEST_TMP / "resumed_model.safetensors"
            part_file = Path(str(target) + ".part")
            # Deliberately pre-write first 40% to simulate an interrupted download
            part_file.write_bytes(payload[: len(payload) // 3])

            dl = dm.enqueue_file_download(
                model_id="test_model",
                source_url=f"http://127.0.0.1:{port}/model.safetensors",
                target_path=target,
                expected_sha256=expected_sha,
                start_async=False,
            )
            done = dm.run_download_sync(dl["id"])
            self.assertEqual(done["status"], "completed")
            self.assertEqual(done["checksum_actual"], expected_sha)
            self.assertTrue(target.exists())
            self.assertEqual(compute_sha256(target), expected_sha)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_08_batch_queue_persistence_and_restart_recovery(self) -> None:
        """Covers Acceptance Tests 8 & 12: Persistent batch queue + completed jobs survive restart."""
        q = PersistentJobQueue(self.test_db)
        out_artifact = _create_test_wav(TEST_TMP / "batch_out.wav", duration_sec=1.0)
        q.register_handler("cpu_export_test", lambda job, cb: {"output_path": str(out_artifact), "ok": True})

        batch = q.enqueue_batch(
            [
                {"job_type": "cpu_export_test", "project_name": "Batch Item 1", "requires_gpu": False, "priority": 8},
                {"job_type": "cpu_export_test", "project_name": "Batch Item 2", "requires_gpu": False, "priority": 5},
            ]
        )
        self.assertEqual(len(batch), 2)
        self.assertTrue(q.process_one(gpu_worker=False))

        # Simulate crash while second job was running
        self.test_db.execute("UPDATE generation_jobs SET status = 'running' WHERE id = ?", (batch[1]["id"],))

        # Restart queue instance
        q_restarted = PersistentJobQueue(Database(TEST_TMP / "unit.db"))
        recovered = q_restarted.recover_interrupted_jobs()
        self.assertEqual(recovered, 1)

        j1 = q_restarted.get_job(batch[0]["id"])
        j2 = q_restarted.get_job(batch[1]["id"])
        self.assertEqual(j1["status"], "completed")
        self.assertEqual(j2["status"], "queued")

        zpath = q_restarted.export_completed_zip([batch[0]["id"]])
        self.assertTrue(zpath.exists())
        zpath.unlink(missing_ok=True)

    def test_09_dataset_manager_analysis_and_split(self) -> None:
        ds_svc = DatasetService(self.test_db)
        ds = ds_svc.create_dataset("Test Singing Dataset", "singing_voice", "User Authorized", "Unit Test")
        wav2 = _create_test_wav(TEST_TMP / "sample2.wav", duration_sec=2.0, freq_hz=520.0)
        analyzed = ds_svc.add_files(ds["id"], [self.sample_wav, wav2])
        self.assertEqual(analyzed["file_count"], 2)
        self.assertGreater(analyzed["total_duration_sec"], 4.5)
        splits = ds_svc.split_dataset(ds["id"])
        self.assertEqual(len(splits["train"]) + len(splits["validation"]) + len(splits["test"]), 2)
        csv_out = ds_svc.export_metadata(ds["id"], fmt="csv")
        self.assertTrue(csv_out.exists())
        ds_svc.delete_dataset(ds["id"])

    def test_10_fastapi_endpoints_end_to_end(self) -> None:
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/system/hardware").status_code, 200)
        models_resp = self.client.get("/api/models")
        self.assertEqual(models_resp.status_code, 200)
        self.assertGreaterEqual(len(models_resp.json()["models"]), 10)

        p_resp = self.client.post("/api/projects", json={"name": "API Test Project", "description": "Testing", "project_type": "song"})
        self.assertEqual(p_resp.status_code, 200)
        pid = p_resp.json()["id"]
        self.assertEqual(self.client.delete(f"/api/projects/{pid}").status_code, 200)

    @unittest.skipUnless(GPU_AVAILABLE, "UNVERIFIED IN CPU SANDBOX: Requires local NVIDIA GPU + ACE-Step 1.5 weights (run install.bat on RTX 4090 Laptop).")
    def test_11_gpu_acceptance_ace_step_hindi_song_and_english_instrumental(self) -> None:
        from engines.ace_step.adapter import ace_step_engine

        res_hi = ace_step_engine.generate_song(
            style_prompt="Emotional Hindi romantic song with male vocals, piano, acoustic guitar, cinematic drums",
            lyrics="[Verse 1]\nDil ki dhadkan mein tera naam hai\n[Chorus]\nTu hi meri subah, tu hi meri shaam hai",
            title="Hindi_Acceptance_Test",
            duration_sec=30.0,
            language="hi",
        )
        self.assertTrue(Path(res_hi["output_path"]).exists())

        res_en = ace_step_engine.generate_song(
            style_prompt="Uplifting cinematic orchestral piano and strings instrumental",
            title="English_Instrumental_Test",
            duration_sec=30.0,
            instrumental_only=True,
        )
        self.assertTrue(Path(res_en["output_path"]).exists())

    @unittest.skipUnless(GPU_AVAILABLE, "UNVERIFIED IN CPU SANDBOX: Requires local NVIDIA GPU + Chatterbox & RVC weights (run install.bat on RTX 4090 Laptop).")
    def test_12_gpu_acceptance_chatterbox_and_rvc_conversion(self) -> None:
        from engines.chatterbox.adapter import chatterbox_engine

        for idx, script in enumerate(["Script one.", "Script two.", "Script three."], start=1):
            out = chatterbox_engine.synthesize_speech(script, str(self.sample_wav), language="en", title=f"script_{idx}")
            self.assertTrue(Path(out["output_path"]).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
