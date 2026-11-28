from typing import Protocol

from ..value_objects.design_spec import DesignSpec
from ..value_objects.report_document import ReportDocument


class ReportRenderer(Protocol):
    async def render(self, document: ReportDocument, spec: DesignSpec) -> tuple[bytes, int]:
        """Return (pdf_bytes, page_count)."""
        ...
