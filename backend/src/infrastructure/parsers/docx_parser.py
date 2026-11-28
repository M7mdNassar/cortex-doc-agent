import asyncio
from pathlib import Path

import docx

from src.domain.ports.parser import DocumentParser
from src.domain.value_objects.parsed_element import ParsedElement


class DOCXParser(DocumentParser):
    def supports(self, file_type: str) -> bool:
        return file_type.lower() in [
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ]

    def _extract(self, file_path: Path) -> list[ParsedElement]:
        doc = docx.Document(str(file_path))
        elements: list[ParsedElement] = []

        # Paragraphs are treated as a single block on page 1 — python-docx
        # exposes no page boundaries, so everything shares one page number.
        text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
        if text:
            elements.append(ParsedElement(text=text, page=1))

        for table in doc.tables:
            md = self._to_markdown(table)
            if md:
                elements.append(ParsedElement(text=md, page=1, is_table=True))

        return elements

    @staticmethod
    def _to_markdown(table: "docx.table.Table") -> str:
        """Render a python-docx Table as valid Markdown.

        Emits the header separator row (`|---|---|`) so downstream
        ``TableExtractor`` / ``DataAnalysis`` parse it correctly (M1).
        Empty cells are rendered as ``""`` — never the literal ``"None"``
        (which poisons pandas numeric conversion).
        """
        rows = list(table.rows)
        if not rows:
            return ""

        def _cell_text(cell: object) -> str:
            value = getattr(cell, "text", "")
            return (value or "").strip().replace("|", "\\|")

        header = [_cell_text(c) for c in rows[0].cells]
        if not any(header):
            return ""

        lines: list[str] = []
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + "|".join(["---"] * len(header)) + "|")

        for row in rows[1:]:
            cells = [_cell_text(c) for c in row.cells]
            # Pad or trim to match header length so the table stays rectangular.
            if len(cells) < len(header):
                cells += [""] * (len(header) - len(cells))
            elif len(cells) > len(header):
                cells = cells[: len(header)]
            lines.append("| " + " | ".join(cells) + " |")

        return "\n".join(lines) + "\n"

    async def parse(self, file_path: Path) -> list[ParsedElement]:
        return await asyncio.to_thread(self._extract, file_path)
