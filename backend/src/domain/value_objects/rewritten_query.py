from dataclasses import dataclass, field
from typing import Any


@dataclass
class RewrittenQuery:
    query: str
    resolved_question: str
    filters: dict[str, Any] = field(default_factory=dict)
