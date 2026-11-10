import re

from src.domain.value_objects.parsed_element import ParsedElement


class TextCleaner:
    def clean(self, elements: list[ParsedElement]) -> list[ParsedElement]:
        """Cleans text by removing repetitive headers, footers, and extra whitespace."""
        cleaned_elements = []
        for el in elements:
            if el.is_table:
                cleaned_elements.append(el)
                continue

            text = el.text
            # 1. Remove excessive whitespace and newlines
            text = re.sub(r"\s+", " ", text).strip()

            # 2. Remove common PDF header/footer patterns (e.g., "Page 1 of 10")
            text = re.sub(r"Page \d+( of \d+)?", "", text, flags=re.IGNORECASE)

            # 3. Remove isolated page numbers
            text = re.sub(r"^\d+$", "", text, flags=re.MULTILINE).strip()

            if text:  # Only add if there's actual content left
                cleaned_elements.append(
                    ParsedElement(text=text, page=el.page, section=el.section, is_table=False)
                )
        return cleaned_elements
