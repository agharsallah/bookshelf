"""When two names are one word, where words stand in a text, and what counts as easy."""

import json
from pathlib import Path

import pytest

from app.glossary.domain.checks import EasyCheck, usable
from app.glossary.domain.names import Finder, key, spellings

CASES = json.loads((Path(__file__).parents[3] / "contracts/glossary-names.cases.json").read_text())


@pytest.mark.parametrize(
    "names",
    [
        ("Fine-tuning", "fine tuning", "finetuning", "FINE\u2011TUNING"),
        ("LLM", "LLMs", "llm"),
        ("Neural network", "neural networks"),
    ],
)
def test_one_word_has_one_key(names):
    assert len({key(n) for n in names}) == 1


def test_different_words_keep_different_keys():
    assert len({key(n) for n in ("C", "C++", "loss", "los", "LoRA", "QLoRA")}) == 6


def test_a_name_with_its_abbreviation_is_two_spellings():
    assert spellings(["Large language model (LLM)", "LLMs", "large-language model"]) == [
        "Large language model",
        "LLM",
    ]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["names"][0])
def test_words_are_found_as_the_shared_cases_say(case):
    finder = Finder({name: name for name in case["names"]})
    by_key = {key(n): n for n in case["names"]}
    wanted = [by_key.get(key(f)) or by_key[key(f[:-2])] for f in case["found"]]
    assert finder.find(case["text"]) == list(dict.fromkeys(wanted))


def word(term, *also, meaning="Something easy.", example="Like a shop."):
    return {"term": term, "also": list(also), "meaning": meaning, "example": example}


def test_an_easy_explanation_passes():
    rag = word("Retrieval", "RAG", meaning="Letting an AI look things up. RAG is its short name.")
    assert EasyCheck(["RAG", "Retrieval"]).problem(rag) is None


@pytest.mark.parametrize(
    ("meaning", "problem"),
    [
        ("An LLM that reads first.", "LLM is not explained"),
        ("Search with rerankers.", "needs a hard word: Reranker"),
        ("A model that reads first.", "needs a hard word: model"),
        ("word " * 30, "a sentence has more than"),
    ],
)
def test_what_needs_background_is_named(meaning, problem):
    assert problem in EasyCheck(["Reranker"]).problem(word("RAG", meaning=meaning))


def test_a_word_no_text_writes_is_not_usable():
    assert usable(word("Retrieval", "RAG"), "We use RAG.")
    assert not usable(word("Diffusion"), "We use RAG.")
