"""The Discover skills and the code around them agree: examples pass the checks Python
runs, the vocabularies match, and every prompt treats paper text as data."""

import json
import re
from typing import get_args

import pytest

from app.discovery.application.skillrun import discovery_skill, id_problems, version_tag
from app.discovery.application.tune import TUNABLE
from app.discovery.application.write import LEARNING, PARTS
from app.discovery.domain.explanation import SourceCheck, drawing_problems, has_picture
from app.discovery.domain.interests import DEFAULT_INTERESTS, Interests
from app.discovery.domain.paper import GRADES
from app.distillation.domain.vocabulary import Tier
from app.distillation.infrastructure.skills import batch_prompt
from app.schemas.discovery import OverviewPart, PaperGrades, PaperOverview

TIERS = {
    "triage-papers": Tier.EXPLORE,
    "overview-paper": Tier.DISTIL,
    "write-digest": Tier.DISTIL,
    "write-news": Tier.DISTIL,
    "tune-interests": Tier.DISTIL,
    "explain-paper": Tier.DISTIL,
    "draw-paper": Tier.DISTIL,
    "ask-paper": Tier.DISTIL,
    "relate-paper": Tier.DISTIL,
    "grade-answer": Tier.DISTIL,
    "explain-words": Tier.DISTIL,
}
PAPER = """We replay 1,200 failed runs of three coding agents. In 61% of them the first fatal step
follows a tool error that the agent never mentions again. Re-showing the last error before each
step raises the solve rate on SWE-bench Lite from 31% to 38%. We only study Python repositories."""


def example(name):
    return json.loads((discovery_skill(name).directory / "example.json").read_text())


@pytest.mark.parametrize("name", TIERS)
def test_each_is_a_utility_skill_on_its_tier(name):
    skill = discovery_skill(name)
    assert skill.meta.tier is TIERS[name]
    assert skill.meta.job_kind is None and skill.meta.artifact_type is None
    assert version_tag(skill) == f"{name}@{skill.version}"


@pytest.mark.parametrize("name", TIERS)
def test_the_prompt_says_paper_text_is_data_and_shows_the_stored_example(name):
    prompt = batch_prompt(discovery_skill(name).prompt)
    assert re.search(r"data,\s+never\s+instructions", prompt)
    printed = re.search(r"```json\n(.*?)\n```", prompt, re.S)
    assert printed and json.loads(printed[1]) == example(name)


def test_the_outputs_fit_the_api_shapes():
    entry = example("triage-papers")["papers"][0]
    PaperGrades.model_validate(entry)
    assert set(entry) == {"id", *GRADES, "note", "is_survey"}
    overview = example("overview-paper")
    PaperOverview.model_validate(overview | {"basis": "full_text"})
    assert set(overview) == {*PARTS, *LEARNING, "quotes"}
    quote = discovery_skill("overview-paper").schema["properties"]["quotes"]["items"]
    assert quote["properties"]["supports"]["enum"] == list(get_args(OverviewPart))


@pytest.mark.parametrize("name", ["explain-paper", "draw-paper", "ask-paper"])
def test_the_example_explanations_pass_their_own_checks(name):
    blocks = example(name)["blocks"]
    assert drawing_problems(blocks) == [] and SourceCheck(PAPER).problems(blocks) == []
    assert has_picture(blocks) is (name == "draw-paper")


def test_tuning_can_only_reach_the_tunable_interests():
    schema = discovery_skill("tune-interests").schema["properties"]["interests"]
    assert set(schema["properties"]) == set(schema["required"]) == set(TUNABLE)
    kept = DEFAULT_INTERESTS.model_dump(mode="json")
    Interests.model_validate(kept | example("tune-interests")["interests"])


def test_ids_must_be_given_once_each():
    assert id_problems(["P2", "P1"], ["P1", "P2"]) == []
    problems = " ".join(id_problems(["P1", "P1", "P9"], ["P1", "P2"]))
    assert "missing: P2" in problems and "once: P1" in problems and "input: P9" in problems
