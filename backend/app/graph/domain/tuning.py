"""How alike two passages must be before the graph joins them."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Tuning:
    """Thresholds, measured on bge-small over the live shelf (docs/ARCHITECTURE.md §11)."""

    min_chars: int = 120
    echo_floor: float = 0.84
    echo_percentile: float = 0.95
    min_echoes: int = 2
    echo_partners: int = 4
    paraphrase_floor: float = 0.79
    paraphrase_gap: float = 0.07
    paraphrase_per_concept: int = 4
    paraphrase_candidates: int = 12
    without: tuple[str, ...] = ()  # documents left out: those that are as they are
