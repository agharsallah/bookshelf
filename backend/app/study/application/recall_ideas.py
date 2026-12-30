"""A chapter's key ideas: the answer key a recall is graded against.

The preferred `salience_marks` (mark-salience) when the chapter has them: its core ideas and
key points, verbatim sentences each citing its block. Otherwise the preferred chapter
distillation's cited spans. Each idea gets a short id (`I1`, `I2`…) so the model grades by
id and every cite in the grade comes from here, never from the model.
"""

import uuid

from sqlmodel import Session

from app.distillation.application import artifacts
from app.distillation.domain.vocabulary import ArtifactType
from app.study.domain.ideas import Idea, from_distillation, from_marks


def key_ideas(session: Session, document_id: uuid.UUID, unit: str) -> list[Idea]:
    """The chapter's key ideas, or [] when it has neither marks nor a distillation yet."""
    kinds = [ArtifactType.SALIENCE_MARKS, ArtifactType.CHAPTER_DISTILLATION]
    found = artifacts.preferred(session, document_id, kinds)
    marks = found.get((ArtifactType.SALIENCE_MARKS, unit))
    if marks is not None and (ideas := from_marks(marks.body)):
        return ideas
    distillation = found.get((ArtifactType.CHAPTER_DISTILLATION, unit))
    return from_distillation(distillation.body) if distillation is not None else []
