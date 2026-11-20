import asyncio
import io
from dataclasses import dataclass
from pathlib import Path

import structlog
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

from src.core.config import settings
from src.core.errors import OcrError

logger = structlog.get_logger(__name__)

# Belt-and-braces — PIL has its own cap, but we enforce one consistent
# limit so failure messages are predictable.
Image.MAX_IMAGE_PIXELS = 40_000_000  # ~6300 × 6300


@dataclass
class PreparedImage:
    image_bytes: bytes
    mime_type: str
    page: int
    original_size: tuple[int, int]


class ImagePreprocessor:
    """Normalize uploaded images before OCR.

    Every step is optional; every step has a fallback. Designed to be run
    once per (image, page) and be free of side effects so it can later be
    used for non-OCR paths (thumbnails, thumbnails for previews).
    """

    MIN_SIDE_PX = 150  # reject avatars / icons
    MAX_LONG_EDGE_PX = 4000  # downscale for both speed and accuracy
    LOW_CONTRAST_STD = 40.0  # autocontrast trigger

    async def preprocess(self, file_path: Path) -> list[PreparedImage]:
        return await asyncio.to_thread(self._sync_preprocess, file_path)

    # ------------------------------------------------------------------ #
    # Internals                                                          #
    # ------------------------------------------------------------------ #

    def _sync_preprocess(self, file_path: Path) -> list[PreparedImage]:
        try:
            with Image.open(file_path) as img:
                return self._prepare_all_pages(img)
        except UnidentifiedImageError as e:
            raise OcrError(
                "INVALID_IMAGE",
                f"Cannot read file as an image: {e}",
                status_code=400,
            ) from e
        except Image.DecompressionBombError as e:
            raise OcrError(
                "TOO_LARGE",
                f"Image would exhaust memory if decoded: {e}",
                status_code=413,
            ) from e

    def _prepare_all_pages(self, img: Image.Image) -> list[PreparedImage]:
        # Only TIFF supports multiple pages in Pillow; every other format
        # returns 1 frame. The generic iteration below handles both.
        n_pages = getattr(img, "n_frames", 1)
        if n_pages > settings.OCR_MAX_IMAGE_PAGES:
            raise OcrError(
                "TOO_MANY_PAGES",
                f"Image has {n_pages} pages; max is {settings.OCR_MAX_IMAGE_PAGES}.",
                status_code=413,
            )

        prepared: list[PreparedImage] = []
        for i, frame in enumerate(ImageSequence.Iterator(img), start=1):
            prepared.append(self._prepare_frame(frame, page=i))
        return prepared

    def _prepare_frame(self, frame: Image.Image, page: int) -> PreparedImage:
        # 1. Drop alpha / palette / CMYK — models expect RGB.
        if frame.mode not in ("RGB", "L"):
            frame = frame.convert("RGB")

        # 2. Honor EXIF orientation (phone photos are frequently rotated).
        frame = ImageOps.exif_transpose(frame)

        w, h = frame.size
        if min(w, h) < self.MIN_SIDE_PX:
            raise OcrError(
                "TOO_SMALL",
                f"Image is too small ({w}×{h}px). Minimum side is {self.MIN_SIDE_PX}px.",
                status_code=400,
            )

        # 3. Downscale very large scans. Improves both speed and accuracy —
        #    RapidOCR's detector is trained on ~1024–2048 px patches.
        long_edge = max(w, h)
        if long_edge > self.MAX_LONG_EDGE_PX:
            scale = self.MAX_LONG_EDGE_PX / long_edge
            new_size = (int(w * scale), int(h * scale))
            frame = frame.resize(new_size, Image.LANCZOS)
            logger.info(f"Downscaled image {w}×{h} → {new_size[0]}×{new_size[1]}")

        # 4. Autocontrast only when needed — avoids burning CPU and avoids
        #    amplifying JPEG artifacts on already-clean screenshots.
        if self._is_low_contrast(frame):
            logger.info("Low-contrast image detected — applying autocontrast")
            frame = ImageOps.autocontrast(frame, cutoff=1)

        # 5. Encode as PNG (lossless; both RapidOCR and Groq accept it).
        buf = io.BytesIO()
        frame.save(buf, format="PNG", optimize=False)
        return PreparedImage(
            image_bytes=buf.getvalue(),
            mime_type="image/png",
            page=page,
            original_size=(w, h),
        )

    def _is_low_contrast(self, img: Image.Image) -> bool:
        """Cheap heuristic: standard deviation of luminance < 40."""
        try:
            import numpy as np

            arr = np.asarray(img.convert("L"), dtype=np.uint8)
            # Sample a ~200×200 grid so cost is O(1) regardless of size.
            step = max(1, min(arr.shape) // 200)
            return float(arr[::step, ::step].std()) < self.LOW_CONTRAST_STD
        except Exception:
            # Never let preprocessing fail over a heuristic — just skip it.
            return False
