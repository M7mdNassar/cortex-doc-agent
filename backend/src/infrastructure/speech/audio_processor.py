import asyncio
import contextlib
import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import structlog

from src.core.errors import AudioError

logger = structlog.get_logger(__name__)

# Only analyze the first ~10 s for silence. Full-file volume detection on a
# 5-minute recording costs 2–4 s of CPU; the first 10 s catch the "user
# pressed record and said nothing" case, which is the dominant failure mode.
_VOLUME_PROBE_SECONDS = 10


@dataclass
class AudioInfo:
    duration_s: float
    codec: str
    container: str
    mean_volume_db: float | None = None
    max_volume_db: float | None = None


class AudioProcessor:
    """Validate and normalize uploaded audio using ffprobe/ffmpeg.

    No Python audio dependencies — everything shells out to the ffmpeg
    binaries installed in the Docker image. This keeps the image small
    (~50 MB extra) and avoids PyAV/soundfile/librosa.
    """

    async def probe(self, audio_bytes: bytes) -> AudioInfo:
        """Decode enough to confirm it is audio and extract duration + volume.

        Raises ``AudioError(AUDIO_INVALID)`` if the file cannot be decoded.
        """
        return await asyncio.to_thread(self._probe_sync, audio_bytes)

    def _probe_sync(self, audio_bytes: bytes) -> AudioInfo:
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(audio_bytes)
            tmp_path = Path(f.name)
        try:
            duration = self._ffprobe_duration(tmp_path)
            codec = self._ffprobe_codec(tmp_path)
            mean_db, max_db = self._ffmpeg_volumedetect(tmp_path)
            return AudioInfo(
                duration_s=duration,
                codec=codec,
                container="unknown",
                mean_volume_db=mean_db,
                max_volume_db=max_db,
            )
        finally:
            with contextlib.suppress(OSError):
                tmp_path.unlink()

    # ------------------------------------------------------------------ #
    # ffprobe/ffmpeg helpers                                             #
    # ------------------------------------------------------------------ #

    def _ffprobe_duration(self, path: Path) -> float:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=15, check=True)
            data = json.loads(result.stdout or b"{}")
            dur = float(data.get("format", {}).get("duration", 0) or 0)
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            ValueError,
            json.JSONDecodeError,
        ) as e:
            raise AudioError("INVALID", f"Not a decodable audio file: {e}", status_code=400) from e
        if dur <= 0:
            raise AudioError("INVALID", "Audio has zero duration", status_code=400)
        return dur

    def _ffprobe_codec(self, path: Path) -> str:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,codec_type",
            "-of",
            "json",
            str(path),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=15, check=True)
            data = json.loads(result.stdout or b"{}")
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            json.JSONDecodeError,
        ):
            return "unknown"
        streams = data.get("streams", [])
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if not audio_stream:
            raise AudioError("INVALID", "No audio stream found in file", status_code=400)
        return audio_stream.get("codec_name", "unknown")

    def _ffmpeg_volumedetect(self, path: Path) -> tuple[float | None, float | None]:
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-t",
            str(_VOLUME_PROBE_SECONDS),
            "-i",
            str(path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=30)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return None, None
        stderr = result.stderr.decode("utf-8", errors="ignore")
        return (
            self._parse_db(stderr, "mean_volume:"),
            self._parse_db(stderr, "max_volume:"),
        )

    @staticmethod
    def _parse_db(stderr: str, marker: str) -> float | None:
        for line in stderr.splitlines():
            if marker in line:
                part = line.split(marker, 1)[1].strip()
                try:
                    return float(part.split()[0])
                except (ValueError, IndexError):
                    return None
        return None

    # ------------------------------------------------------------------ #
    # Conversion (only used by the faster-whisper fallback)              #
    # ------------------------------------------------------------------ #

    async def to_wav16k_mono(self, audio_bytes: bytes) -> bytes:
        return await asyncio.to_thread(self._to_wav16k_sync, audio_bytes)

    def _to_wav16k_sync(self, audio_bytes: bytes) -> bytes:
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(audio_bytes)
            tmp_in = Path(f.name)
        tmp_out = tmp_in.with_suffix(".wav")
        try:
            cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(tmp_in),
                "-ar",
                "16000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(tmp_out),
            ]
            subprocess.run(cmd, capture_output=True, timeout=60, check=True)
            return tmp_out.read_bytes()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            raise AudioError(
                "CONVERT_FAILED",
                f"Audio conversion failed: {e}",
                status_code=500,
            ) from e
        finally:
            for p in (tmp_in, tmp_out):
                with contextlib.suppress(OSError):
                    p.unlink()
