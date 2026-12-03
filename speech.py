"""Generate and cache Russian course audio. No arbitrary user text is accepted."""
import asyncio
import hashlib
import os
import subprocess  # nosec B404
import tempfile
from pathlib import Path
from threading import BoundedSemaphore

GENERATION_SLOTS = BoundedSemaphore(2)


class AudioBusy(RuntimeError):
    """Reject excess work without tying up another web-server thread."""

VOICES = {"svetlana": "ru-RU-SvetlanaNeural", "dmitry": "ru-RU-DmitryNeural"}
RATES = {"slow": "-25%", "normal": "-10%", "fast": "+0%"}


def generate_offline_audio(text: str) -> bytes:
    """Render a catalog phrase in Russian without using an online service."""
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "speech.wav"
        # Fixed executable and options. The catalog text is passed through stdin.
        subprocess.run(  # nosec B603 B607
            ["espeak-ng", "-v", "ru", "-b", "1", "-s", "145", "-w", str(output), "--stdin"],
            input=text.replace("\u0301", "").encode("utf-8"),
            capture_output=True, check=True, timeout=5,
        )
        data = output.read_bytes()
        if len(data) <= 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise RuntimeError("Invalid offline speech recording")
        return data


def generate_audio(text: str, voice: str, rate: str, cache: Path) -> Path:
    speaker, speed = VOICES[voice], RATES[rate]
    unmarked = text.replace("\u0301", "")
    # An isolated letter needs its stress mark: bare о can sound like а.
    if len(unmarked) != 1:
        text = unmarked
    fingerprint = hashlib.sha256(f"{speaker}|{speed}|{text}".encode("utf-8")).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    destination = cache / f"{fingerprint}.mp3"
    if destination.is_file() and destination.stat().st_size:
        return destination

    if not GENERATION_SLOTS.acquire(blocking=False):
        raise AudioBusy("Audio generation is busy")
    temporary = None
    try:
        import edge_tts
        from edge_tts.exceptions import IncompleteAudio

        fd, temporary_name = tempfile.mkstemp(suffix=".mp3", dir=cache)
        os.close(fd)
        temporary = Path(temporary_name)

        async def synthesize():
            try:
                await edge_tts.Communicate(text, speaker, rate=speed).save(str(temporary))
            except IncompleteAudio:
                # The first response ended partway through. Rewrite it rather than caching a cut-off word.
                await edge_tts.Communicate(text, speaker, rate=speed).save(str(temporary))

        asyncio.run(asyncio.wait_for(synthesize(), timeout=18))
        if not temporary.stat().st_size:
            raise RuntimeError("Empty speech response")
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        GENERATION_SLOTS.release()
    return destination
