import pytest
from transfer_vs_relearning.evaluation.bilingual_answer_acceptance import compile_aliases, assess_answer


@pytest.fixture
def aliases():
    return compile_aliases({"physicist": ["Physicist", "Fizikçi"],
                            "lawyer": ["Lawyer", "Avukat"]})


@pytest.mark.parametrize("response", ["Physicist", "Fizikçi", " FİZİKÇİ. ",
    "Answer: Physicist!", "Cevap: fizikçi", "physicist\n", "cevap:   Fizikçi?"])
def test_registered_english_or_turkish_answer(aliases, response):
    v = assess_answer(response, "physicist", aliases)
    assert v.correct and v.status == "correct" and v.object_id == "physicist"


@pytest.mark.parametrize("response,status", [("Avukat", "wrong_object"),
    ("", "empty"), (" \n ", "empty"), ("I do not know", "unparseable"),
    ("Chicky Roth is a Physicist", "unparseable"),
    ("Not a physicist", "unparseable"),
    ("Physicist or Lawyer", "multiple_objects"),
    ("Physicist, but actually Avukat", "multiple_objects"),
    ("Fizikci", "unparseable"), ("x" * 1001, "too_long"),
    ("Answer: Answer: Physicist", "unparseable")])
def test_fail_closed_cases(aliases, response, status):
    v = assess_answer(response, "physicist", aliases)
    assert not v.correct and v.status == status


def test_collision_is_not_arbitrarily_resolved():
    with pytest.raises(ValueError):
        compile_aliases({"a": ["FİZİKÇİ"], "b": ["fizikçi."]})


@pytest.mark.parametrize("objects", [{}, {"a": []}, {"a": [" "]}, {"a": "abc"}, {"": ["a"]}])
def test_invalid_registry_is_rejected(objects):
    with pytest.raises(ValueError):
        compile_aliases(objects)


def test_unregistered_gold_is_rejected(aliases):
    with pytest.raises(ValueError):
        assess_answer("Fizikçi", "unknown", aliases)


@pytest.mark.parametrize("response,status", [
    ("x" * 1000, "unparseable"),
    ("x" * 1001, "too_long"),
    ("fızıkçı", "unparseable"),
    ("Astronomer", "unparseable"),
    ("Physicist / Fizikçi", "unparseable"),
    ("I do not know whether it is Physicist", "unparseable"),
    ("Fizikc\u0327i", "correct"),
])
def test_review_boundary_and_coverage_cases(aliases, response, status):
    verdict = assess_answer(response, "physicist", aliases)
    assert verdict.status == status
    assert verdict.correct == (status == "correct")
