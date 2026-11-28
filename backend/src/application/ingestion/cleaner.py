import re

from src.domain.value_objects.parsed_element import ParsedElement

# Match page markers ONLY when they occupy an entire line — i.e. a header or
# footer. This preserves legitimate text like "Page 5 shows the results".
_PAGE_MARKER_LINE = re.compile(
    r"^[ \t]*(?:"
    r"[Pp]age\s+\d+(?:\s+(?:of|/)\s+\d+)?"  # "Page 5", "Page 5 of 10", "Page 5/10"
    r"|\d+\s+of\s+\d+"  # "5 of 10"
    r"|\d+"  # bare number (isolated footer)
    r"|[-–—]\s*\d+\s*[-–—]"  # "- 5 -"
    r")[ \t]*$",
    re.MULTILINE,
)


class TextCleaner:
    def clean(self, elements: list[ParsedElement]) -> list[ParsedElement]:
        cleaned: list[ParsedElement] = []

        for el in elements:
            if el.is_table:
                cleaned.append(el)
                continue

            text = el.text

            # 1. Remove page markers only when they stand alone on a line.
            text = _PAGE_MARKER_LINE.sub("", text)

            # 2. Collapse all whitespace into single spaces (preserves no
            #    paragraph structure — sentence splitter works on spaces).
            text = re.sub(r"\s+", " ", text).strip()

            if text:
                cleaned.append(
                    ParsedElement(
                        text=text,
                        page=el.page,
                        section=el.section,
                        is_table=False,
                    )
                )

        return cleaned
