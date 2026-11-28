import contextlib
from pathlib import Path

import structlog

from src.core.config import settings

logger = structlog.get_logger(__name__)


class ReportStorage:
    """Filesystem storage for generated PDFs.

    Layout: {DATA_DIR}/reports/{report_id}.pdf
    """

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or (Path(settings.DATA_DIR) / "reports")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, report_id: str) -> Path:
        return self.base_dir / f"{report_id}.pdf"

    def write(self, report_id: str, pdf_bytes: bytes) -> Path:
        path = self.path_for(report_id)
        path.write_bytes(pdf_bytes)
        return path

    def delete(self, report_id: str) -> None:
        with contextlib.suppress(FileNotFoundError):
            self.path_for(report_id).unlink()
