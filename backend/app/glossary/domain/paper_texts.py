"""What the app says about one paper: the texts whose words may need explaining."""

import hashlib
import json
import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PaperTexts:
    title: str
    texts: tuple[str, ...]
    paper_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    # Terms its overview explains: name → explanation, however hard
    terms: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> uuid.UUID:
        found = self.paper_id or self.document_id
        assert found is not None  # noqa: S101  (one of the two is always given)
        return found

    @property
    def body(self) -> str:
        return "\n\n".join(self.texts)

    @property
    def hash(self) -> str:
        return hashlib.sha256(json.dumps(self.texts).encode()).hexdigest()
