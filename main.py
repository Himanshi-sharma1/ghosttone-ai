"""GhostTone AI – Voice Cloning Backend (FastAPI + Coqui XTTS v2, streaming).

Environment Variables:
    PORT: Server port (default: 9873)
    HOST: Server host (default: 0.0.0.0)
    UPLOAD_FOLDER: Path for uploaded samples (default: ./uploads)
    OUTPUT_FOLDER: Path for generated audio (default: ./outputs)
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import shutil
import struct
import tempfile
import threading
import time
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import numpy as np
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydub import AudioSegment
from scipy.signal import lfilter

os.environ.setdefault("COQUI_TOS_AGREED", "1")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("ghosttone")

# Configuration via environment variables
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.environ.get("UPLOAD_FOLDER", BASE_DIR / "uploads"))
OUTPUT_DIR = Path(os.environ.get("OUTPUT_FOLDER", BASE_DIR / "outputs"))
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

torch.set_num_threads(max(1, os.cpu_count() or 4))

MODEL_NAME = "tts_models/multilingual/multi-dataset/xtts_v2"
SUPPORTED_LANGS = [
    "en", "es", "fr", "de", "it", "pt", "pl", "tr", "ru", "nl",
    "cs", "ar", "zh-cn", "ja", "hu", "ko", "hi",
]
ACCEPTED_AUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".webm", ".oga"}
MIN_REF_SECONDS = 6.0
MAX_REF_SECONDS = 30.0
MAX_TEXT_CHARS = 600
OUT_SR = 24000  # XTTS v2 outputs 24 kHz
EQ_CENTER_HZ = 4500
EQ_GAIN_DB = 4.0
EQ_Q = 1.0
STREAM_CHUNK = 20  # tokens per chunk – smaller = first audio sooner

app = FastAPI(title="GhostTone AI", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Model loader
# ---------------------------------------------------------------------------
_model_lock = threading.Lock()
_infer_lock = threading.Lock()
_xtts = None  # underlying Xtts model (for streaming + conditioning)
_model_status = {"state": "pending", "message": "Model not yet loaded"}


def _load_model():
    """Load XTTS v2 once and cache its underlying Xtts instance."""
    global _xtts
    if _xtts is not None:
        return _xtts
    with _model_lock:
        if _xtts is not None:
            return _xtts
        log.info("Loading Coqui XTTS v2 (CPU) …")
        _model_status.update(state="loading", message="Downloading / loading XTTS v2 weights")
        try:
            from TTS.api import TTS  # noqa: WPS433
            tts = TTS(model_name=MODEL_NAME, progress_bar=False, gpu=False)
            # The high-level wrapper holds the real model here:
            _xtts = tts.synthesizer.tts_model
            _xtts.eval()
            _model_status.update(state="ready", message="XTTS v2 ready (streaming)")
            log.info("XTTS v2 loaded.")
        except Exception as exc:
            _model_status.update(state="error", message=f"Model load failed: {exc}")
            log.exception("Failed to load XTTS v2")
            raise
    return _xtts


@app.on_event("startup")
def _eager_load_model() -> None:
    threading.Thread(target=lambda: _safe(_load_model), daemon=True).start()


def _safe(fn):
    try:
        fn()
    except Exception:
        log.exception("background load failed")


# ---------------------------------------------------------------------------
# Audio helpers
# ---------------------------------------------------------------------------
def _save_upload(upload: UploadFile, dest: Path) -> None:
    with dest.open("wb") as fh:
        shutil.copyfileobj(upload.file, fh)


def _normalize_reference(src: Path) -> tuple[Path, float]:
    """Convert any incoming sample to 22.05 kHz mono WAV. Returns (path, dur)."""
    audio = AudioSegment.from_file(src)
    duration = len(audio) / 1000.0
    if duration > MAX_REF_SECONDS:
        audio = audio[: int(MAX_REF_SECONDS * 1000)]
        duration = MAX_REF_SECONDS
    audio = audio.set_channels(1).set_frame_rate(22050)
    out = src.with_suffix(".norm.wav")
    audio.export(out, format="wav")
    return out, duration


def _peaking_biquad(sr: int, center: float, q: float, gain_db: float):
    """Cookbook RBJ peaking-EQ biquad coefficients."""
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * np.pi * center / sr
    alpha = np.sin(w0) / (2 * q)
    cos_w0 = np.cos(w0)
    b0 = 1 + alpha * A
    b1 = -2 * cos_w0
    b2 = 1 - alpha * A
    a0 = 1 + alpha / A
    a1 = -2 * cos_w0
    a2 = 1 - alpha / A
    b = np.array([b0, b1, b2]) / a0
    a = np.array([1.0, a1 / a0, a2 / a0])
    return b, a


_EQ_B, _EQ_A = _peaking_biquad(OUT_SR, EQ_CENTER_HZ, EQ_Q, EQ_GAIN_DB)


def _apply_eq(float_samples: np.ndarray, state: Optional[np.ndarray] = None):
    """Apply the 4.5 kHz peaking-EQ filter with optional stateful continuity."""
    if state is None:
        zi = np.zeros(max(len(_EQ_A), len(_EQ_B)) - 1)
    else:
        zi = state
    out, zf = lfilter(_EQ_B, _EQ_A, float_samples, zi=zi)
    # Soft-clip to avoid hard clipping after boost.
    out = np.tanh(out * 0.98) * 0.99
    return out, zf


def _float_to_int16(x: np.ndarray) -> bytes:
    x = np.clip(x, -1.0, 1.0)
    return (x * 32767.0).astype("<i2").tobytes()


def _wav_stream_header(sr: int = OUT_SR, channels: int = 1, bits: int = 16) -> bytes:
    """Build a 44-byte WAV header with maxed-out sizes for chunked streaming.

    Browsers accept the dummy 0xFFFFFFFF length and play the stream as bytes arrive.
    """
    byte_rate = sr * channels * bits // 8
    block_align = channels * bits // 8
    big = 0xFFFFFFFF
    return (
        b"RIFF" + struct.pack("<I", big) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sr, byte_rate, block_align, bits)
        + b"data" + struct.pack("<I", big)
    )


def _finalize_wav(path: Path, pcm_int16: bytes, sr: int = OUT_SR) -> None:
    """Write a proper, finite WAV file (for download/replay)."""
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_int16)


# ---------------------------------------------------------------------------
# In-memory job store (conditioning latents + script)
# ---------------------------------------------------------------------------
@dataclass
class StreamJob:
    text: str
    language: str
    gpt_cond_latent: torch.Tensor
    speaker_embedding: torch.Tensor
    ref_duration: float
    created_at: float


_jobs: dict[str, StreamJob] = {}
_jobs_lock = threading.Lock()
_JOB_TTL = 600  # 10 min


def _gc_jobs() -> None:
    now = time.time()
    with _jobs_lock:
        for k in [k for k, j in _jobs.items() if now - j.created_at > _JOB_TTL]:
            _jobs.pop(k, None)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "model": _model_status, "service": "GhostTone AI"}


@app.get("/api/languages")
def languages() -> dict:
    return {"languages": SUPPORTED_LANGS, "min_seconds": MIN_REF_SECONDS, "max_seconds": MAX_REF_SECONDS}


@app.post("/api/prepare")
async def prepare_job(
    text: str = Form(...),
    language: str = Form("en"),
    sample: UploadFile = File(...),
):
    """Validate input, compute conditioning latents, return a job_id for streaming."""
    text = text.strip()
    if not text:
        raise HTTPException(400, "Text cannot be empty.")
    if len(text) > MAX_TEXT_CHARS:
        raise HTTPException(400, f"Text too long (max {MAX_TEXT_CHARS} characters).")
    if language not in SUPPORTED_LANGS:
        raise HTTPException(400, f"Unsupported language '{language}'.")

    ext = Path(sample.filename or "sample.wav").suffix.lower()
    if ext and ext not in ACCEPTED_AUDIO_EXT:
        raise HTTPException(400, f"Unsupported audio format '{ext}'.")

    job_id = uuid.uuid4().hex[:12]
    raw_path = UPLOAD_DIR / f"{job_id}{ext or '.wav'}"
    try:
        _save_upload(sample, raw_path)
    finally:
        await sample.close()

    try:
        norm_path, duration = await asyncio.to_thread(_normalize_reference, raw_path)
    except Exception as exc:
        raw_path.unlink(missing_ok=True)
        raise HTTPException(400, f"Could not decode audio sample: {exc}") from exc

    if duration < MIN_REF_SECONDS:
        raw_path.unlink(missing_ok=True)
        norm_path.unlink(missing_ok=True)
        raise HTTPException(
            400,
            f"Reference too short: {duration:.1f}s. Please upload at least "
            f"{MIN_REF_SECONDS:.0f} seconds of clean speech (6–10 s is ideal).",
        )

    # Compute conditioning latents off the event loop.
    def _compute():
        model = _load_model()
        with _infer_lock:
            gpt_cond_latent, speaker_embedding = model.get_conditioning_latents(
                audio_path=[str(norm_path)],
                gpt_cond_len=min(int(duration), 30),
            )
        return gpt_cond_latent, speaker_embedding

    try:
        gpt_cond_latent, speaker_embedding = await asyncio.to_thread(_compute)
    except Exception as exc:
        log.exception("Conditioning failed")
        raise HTTPException(500, f"Could not derive speaker embedding: {exc}") from exc
    finally:
        raw_path.unlink(missing_ok=True)
        norm_path.unlink(missing_ok=True)

    _gc_jobs()
    with _jobs_lock:
        _jobs[job_id] = StreamJob(
            text=text,
            language=language,
            gpt_cond_latent=gpt_cond_latent,
            speaker_embedding=speaker_embedding,
            ref_duration=duration,
            created_at=time.time(),
        )

    return {
        "job_id": job_id,
        "stream_url": f"/api/stream/{job_id}",
        "download_url": f"/api/audio/{job_id}.wav",
        "ref_duration": round(duration, 2),
        "text": text,
        "language": language,
    }


def _generate_stream(job: StreamJob, job_id: str) -> Iterator[bytes]:
    """Yield a streaming WAV: header + EQ'd PCM chunks. Also persists full WAV."""
    yield _wav_stream_header()

    model = _load_model()
    eq_state: Optional[np.ndarray] = None
    full_pcm = bytearray()
    t0 = time.time()
    first_chunk_at: Optional[float] = None

    try:
        with _infer_lock:
            chunks = model.inference_stream(
                job.text,
                job.language,
                job.gpt_cond_latent,
                job.speaker_embedding,
                stream_chunk_size=STREAM_CHUNK,
                enable_text_splitting=True,
            )
            for chunk in chunks:
                if first_chunk_at is None:
                    first_chunk_at = time.time() - t0
                    log.info("Job %s first audio in %.2fs", job_id, first_chunk_at)
                # chunk is a torch.Tensor (float, 24 kHz, mono) on CPU
                np_chunk = chunk.detach().cpu().numpy().astype(np.float32).reshape(-1)
                eq_chunk, eq_state = _apply_eq(np_chunk, eq_state)
                pcm = _float_to_int16(eq_chunk)
                full_pcm.extend(pcm)
                yield pcm
    except Exception as exc:
        log.exception("Streaming inference failed")
        # We've already sent headers; nothing useful to do but stop.
        return
    finally:
        # Persist a proper WAV for download/replay.
        try:
            if full_pcm:
                _finalize_wav(OUTPUT_DIR / f"{job_id}.wav", bytes(full_pcm))
        except Exception:
            log.exception("Could not finalise WAV for %s", job_id)
        log.info("Job %s done in %.2fs (audio %.2fs)", job_id,
                 time.time() - t0, len(full_pcm) / (OUT_SR * 2))


@app.get("/api/stream/{job_id}")
def stream_audio(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found or expired. Please re-upload.")
    headers = {
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        _generate_stream(job, job_id),
        media_type="audio/wav",
        headers=headers,
    )


# Backwards-compatible non-streaming endpoint: same as before, with EQ added.
@app.post("/api/clone")
async def clone_voice_sync(
    text: str = Form(...),
    language: str = Form("en"),
    sample: UploadFile = File(...),
):
    prepared = await prepare_job(text=text, language=language, sample=sample)
    job_id = prepared["job_id"]
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(500, "Internal: prepared job missing.")

    def _run() -> float:
        start = time.time()
        # Drain the generator to produce the file on disk.
        for _ in _generate_stream(job, job_id):
            pass
        return time.time() - start

    elapsed = await asyncio.to_thread(_run)
    return JSONResponse({
        "job_id": job_id,
        "audio_url": f"/api/audio/{job_id}.wav",
        "duration_seconds": round(elapsed, 2),
        "text": job.text,
        "language": job.language,
        "ref_duration": job.ref_duration,
    })


@app.get("/api/audio/{filename}")
def get_audio(filename: str):
    safe = Path(filename).name
    path = OUTPUT_DIR / safe
    if not path.exists():
        raise HTTPException(404, "Audio not found.")
    return FileResponse(path, media_type="audio/wav", filename=safe)


app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


# Run with: uvicorn main:app --host 0.0.0.0 --port 9873
if __name__ == "__main__":
    import uvicorn
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", 9873))
    uvicorn.run(app, host=host, port=port)
