"""The ideas you spent time with: which mentions a minute or a note counts for."""

import uuid

from app.reader_stats.domain.concepts import concept_rows
from app.reader_stats.domain.facts import Facts, MentionFact
from tests.reader_stats import builders


def mention(name: str, anchor: str, concept_id: uuid.UUID, document_id: uuid.UUID) -> MentionFact:
    return MentionFact(document_id, anchor, concept_id, name, "concept")


def test_time_and_notes_count_for_mentions_at_or_above_the_place_once_each():
    minute = builders.minute(unit="ch01", anchor="ch01/s02/p003", seconds=60)
    note = builders.note("ch01/s02/p003")
    doc = minute.document_id
    loops, stocks = uuid.uuid4(), uuid.uuid4()
    facts = Facts(
        books=(),
        minutes=(minute,),
        notes=(note,),
        mentions=(
            mention("loops", "ch01", loops, doc),
            mention("loops", "ch01/s02/p003", loops, doc),  # the same idea, twice on the path
            mention("stocks", "ch01/s02", stocks, doc),
            mention("beside", "ch01/s0", uuid.uuid4(), doc),  # a prefix, not a parent
            mention("below", "ch01/s02/p003/x1", uuid.uuid4(), doc),
            mention("elsewhere", "ch01", uuid.uuid4(), uuid.uuid4()),  # another book
        ),
    )

    rows = {r.name: (r.seconds, r.notes, r.books) for r in concept_rows(facts)}

    assert rows == {"loops": (60, 1, 1), "stocks": (60, 1, 1)}
