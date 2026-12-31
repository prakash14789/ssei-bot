from __future__ import annotations

import base64
import io
import struct
import wave
from typing import Any

import httpx
from langsmith import traceable

from app.config import get_settings

TARGET_SAMPLE_RATE = 16000


def _decode_pcm16_wav(wav_bytes: bytes) -> tuple[list[int], int]:
    """Read WAV header and return (int16 samples, sample_rate)."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        raw_frames = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got sampwidth={sampwidth}")

    total_samples = len(raw_frames) // 2
    unpacked = struct.unpack(f"<{total_samples}h", raw_frames)
    if channels == 1:
        return list(unpacked), sample_rate

    # Downmix multi-channel to mono
    mono = [
        sum(unpacked[i : i + channels]) // channels
        for i in range(0, len(unpacked), channels)
    ]
    return mono, sample_rate


def _encode_pcm16_wav(samples: list[int], sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


@traceable(name="mic_resampler")
def resample_wav_to_16khz(
    audio_bytes: bytes, declared_sample_rate: int | None = None
) -> dict[str, Any]:
    """
    Ensures incoming audio is 16kHz mono Int16 WAV while emitting full
    telemetry to LangSmith (input sample rate, output rate, bytes, duration).
    """
    if audio_bytes[:4] == b"RIFF":
        samples, in_rate = _decode_pcm16_wav(audio_bytes)
    else:
        in_rate = declared_sample_rate or TARGET_SAMPLE_RATE
        even_len = len(audio_bytes) - (len(audio_bytes) % 2)
        samples = list(struct.unpack(f"<{even_len // 2}h", audio_bytes[:even_len]))

    if in_rate == TARGET_SAMPLE_RATE or not samples:
        wav_16k = _encode_pcm16_wav(samples, TARGET_SAMPLE_RATE)
        duration_ms = round((len(samples) / TARGET_SAMPLE_RATE) * 1000, 1)
        return {
            "wav_bytes": wav_16k,
            "input_sample_rate": in_rate,
            "output_sample_rate": TARGET_SAMPLE_RATE,
            "resampled": False,
            "sample_count": len(samples),
            "duration_ms": duration_ms,
        }

    ratio = in_rate / TARGET_SAMPLE_RATE
    out_len = max(1, int(len(samples) / ratio))
    resampled: list[int] = []
    for i in range(out_len):
        src = i * ratio
        idx = int(src)
        frac = src - idx
        s0 = samples[idx]
        s1 = samples[idx + 1] if idx + 1 < len(samples) else s0
        val = max(-32768, min(32767, round(s0 + frac * (s1 - s0))))
        resampled.append(val)

    wav_16k = _encode_pcm16_wav(resampled, TARGET_SAMPLE_RATE)
    duration_ms = round((len(resampled) / TARGET_SAMPLE_RATE) * 1000, 1)
    return {
        "wav_bytes": wav_16k,
        "input_sample_rate": in_rate,
        "output_sample_rate": TARGET_SAMPLE_RATE,
        "resampled": True,
        "sample_count": len(resampled),
        "duration_ms": duration_ms,
    }


@traceable(name="sarvam_stt")
async def sarvam_stt(wav_16k_bytes: bytes) -> dict[str, Any]:
    """Transcribe 16kHz WAV speech using Sarvam saaras:v4."""
    settings = get_settings()
    if not settings.sarvam_stt_tts_api_key:
        raise RuntimeError(
            "Missing SARVAM_STT_TTS_API_KEY (or SARVAM_API_KEY sk_...) in .env"
        )

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.sarvam.ai/speech-to-text",
            headers={"api-subscription-key": settings.sarvam_stt_tts_api_key},
            files={"file": ("speech.wav", wav_16k_bytes, "audio/wav")},
            data={"model": "saaras:v4", "language_code": "en-IN"},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Sarvam STT error ({resp.status_code}): {resp.text}")
        payload = resp.json()

    transcript = (payload.get("transcript") or "").strip()
    return {
        "transcript": transcript,
        "language_code": payload.get("language_code", "en-IN"),
        "request_id": payload.get("request_id", ""),
    }


@traceable(name="sarvam_tts")
async def sarvam_tts(text: str) -> dict[str, Any]:
    """Synthesize 16kHz WAV speech using Sarvam bulbul:v3."""
    settings = get_settings()
    if not settings.sarvam_stt_tts_api_key:
        raise RuntimeError(
            "Missing SARVAM_STT_TTS_API_KEY (or SARVAM_API_KEY sk_...) in .env"
        )

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.sarvam.ai/text-to-speech",
            headers={
                "Content-Type": "application/json",
                "api-subscription-key": settings.sarvam_stt_tts_api_key,
            },
            json={
                "text": text,
                "target_language_code": "en-IN",
                "speaker": settings.sarvam_tts_speaker,
                "model": "bulbul:v3",
                "speech_sample_rate": TARGET_SAMPLE_RATE,
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Sarvam TTS error ({resp.status_code}): {resp.text}")
        payload = resp.json()

    audios = payload.get("audios") or []
    audio_b64 = audios[0] if audios else ""
    return {
        "audio_base64": audio_b64,
        "speaker": settings.sarvam_tts_speaker,
        "model": "bulbul:v3",
        "char_count": len(text),
        "request_id": payload.get("request_id", ""),
    }


@traceable(name="tts_resampler_check")
def verify_and_resample_tts_audio(audio_base64: str) -> dict[str, Any]:
    """
    Verifies Sarvam TTS output is 16kHz PCM16 for Simli; resamples if mismatched
    and records output audio metrics in LangSmith.
    """
    if not audio_base64:
        return {
            "audio_base64": "",
            "sample_rate": TARGET_SAMPLE_RATE,
            "pcm_bytes": 0,
            "resampled": False,
        }

    raw_wav = base64.b64decode(audio_base64)
    checked = resample_wav_to_16khz(raw_wav)
    final_b64 = (
        base64.b64encode(checked["wav_bytes"]).decode("ascii")
        if checked["resampled"]
        else audio_base64
    )
    return {
        "audio_base64": final_b64,
        "sample_rate": TARGET_SAMPLE_RATE,
        "pcm_bytes": max(0, len(checked["wav_bytes"]) - 44),
        "duration_ms": checked["duration_ms"],
        "resampled": checked["resampled"],
    }
