"""The glossary (docs/GLOSSARY.md): hard words of your papers, explained in easy words."""

from fastapi import APIRouter, Depends, status

from app.api.deps import SessionDep
from app.core.security import require_api_key
from app.glossary.application import explain, views
from app.glossary.infrastructure import store
from app.schemas.glossary import GlossaryPublic, GlossaryWord
from app.schemas.job import JobPublic

router = APIRouter(prefix="/glossary", tags=["glossary"])


@router.get("", response_model=GlossaryPublic, summary="Every word, with papers that use it")
def read_glossary(session: SessionDep) -> GlossaryPublic:
    return views.glossary(session)


@router.get(
    "/words",
    response_model=list[GlossaryWord],
    summary="Every word and its explanation",
    description="What a page needs to mark the hard words in its texts.",
)
def read_words(session: SessionDep) -> list[GlossaryWord]:
    return [GlossaryWord.model_validate(row) for row in store.terms(session)]


@router.get("/words/{key}", response_model=GlossaryWord, summary="One word")
def read_word(key: str, session: SessionDep) -> GlossaryWord:
    return GlossaryWord.model_validate(store.get_term(session, key))


@router.post(
    "/words",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_api_key)],
    summary="Explain the hard words of papers not read yet",
    description="Queues `explain_words`; words that are explained already are kept as they are.",
)
def explain_words(session: SessionDep) -> JobPublic:
    return JobPublic.model_validate(explain.ask(session))
