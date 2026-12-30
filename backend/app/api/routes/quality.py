"""How good search, answers and the model's texts are (docs/QUALITY.md)."""

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.core.config import get_settings
from app.evals import overview as quality
from app.schemas.quality import QualityPublic

router = APIRouter(prefix="/quality", tags=["quality"])


@router.get(
    "",
    response_model=QualityPublic,
    summary="What you marked as wrong, and the test questions",
    description="Per skill version, how many texts there are and how many you marked; the "
    "newest reports; and the latest runs of `python -m app.evals`.",
)
def read_quality(session: SessionDep) -> QualityPublic:
    return quality.overview(session, get_settings().run_logs_dir / "evals")
