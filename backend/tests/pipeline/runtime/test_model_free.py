"""Which jobs a server without an AI sign-in runs, and which it leaves to the owner's app."""

import pytest

from app.core.config import get_settings
from app.distillation.application.execution import SKILL_JOB_KINDS
from app.jobs import worker as worker_module
from app.jobs.model_free import MODEL_FREE_KINDS
from app.jobs.runners import _job_worker
from app.jobs.vocabulary import JobKind
from app.jobs.worker import Worker

ADDING_A_PAPER = {
    JobKind.PAPER_FETCH,
    JobKind.PARSE,
    JobKind.PAPER_STRUCTURE,
    JobKind.PAPER_ENRICH,
    JobKind.EMBED,
}


def test_adding_a_paper_needs_no_model_and_skills_do():
    assert set(MODEL_FREE_KINDS) >= ADDING_A_PAPER
    assert not set(MODEL_FREE_KINDS) & SKILL_JOB_KINDS


def test_the_flag_starts_a_worker_that_claims_only_those_kinds(monkeypatch: pytest.MonkeyPatch):
    started: list[set[JobKind]] = []

    def run(self: Worker, *, once: bool = False) -> int:
        started.append(set(self.kinds()))
        return 0

    monkeypatch.setattr(Worker, "run", run)
    monkeypatch.setattr(worker_module, "_install_signal_handlers", lambda _: None)
    monkeypatch.setattr(
        worker_module,
        "get_settings",
        lambda: get_settings().model_copy(update={"qdrant_url": "http://qdrant"}),
    )

    worker_module.main(["--model-free"])

    assert started == [set(MODEL_FREE_KINDS)]


def test_the_owners_app_can_leave_them_to_the_server():
    settings = get_settings().model_copy(
        update={"api_worker": True, "api_worker_models_only": True}
    )

    background = _job_worker(settings)

    assert background is not None
    kinds = set(background.worker.kinds())
    assert JobKind.DISTIL_SECTION in kinds
    assert not kinds & set(MODEL_FREE_KINDS)
