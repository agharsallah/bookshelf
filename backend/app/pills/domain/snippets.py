"""The words that stand for a pill already harvested, so a composed one never restates it."""

SNIPPET_WORDS = 12  # a harvested pill is named by its headline or its first words


def snippet(text: str, words: int = SNIPPET_WORDS) -> str:
    """The first `words` words of `text`, with an ellipsis when it goes on."""
    parts = text.split()
    return " ".join(parts[:words]) + (" …" if len(parts) > words else "")
