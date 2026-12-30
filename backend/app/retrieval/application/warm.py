"""Load the search models before anyone searches.

Loading them takes tens of seconds on a small server, and the first search used to wait for it.
"""

import logging
import threading
import time

from app.core.config import Environment, Settings

logger = logging.getLogger(__name__)


def worth_warming(settings: Settings) -> bool:
    """A deployment restarts rarely and is searched soon after. A development server restarts
    on every save, and one without vector search never needs the models."""
    return settings.environment is Environment.PRODUCTION and settings.vector_search


def _warm() -> None:
    # Imports FastEmbed and onnxruntime, so only on this thread.
    from app.retrieval.infrastructure.embedding import FastEmbedEmbedder, get_embedder

    started = time.perf_counter()
    try:
        embedder = get_embedder()
        if isinstance(embedder, FastEmbedEmbedder):
            embedder.warm()
    except Exception:  # the first search tries again, and reports what is wrong
        logger.exception("The search models were not loaded ahead of time")
        return
    logger.info("Search is warm", extra={"seconds": round(time.perf_counter() - started, 1)})


def start_warming(settings: Settings) -> threading.Thread | None:
    """Start loading on a thread of its own; startup and other requests do not wait."""
    if not worth_warming(settings):
        return None
    thread = threading.Thread(target=_warm, name="warm-search", daemon=True)
    thread.start()
    return thread
