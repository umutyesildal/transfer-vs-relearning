import pytest
import random
from transfer_vs_relearning.corpora.vngrs.mc4_benchmark_overlap import normalize_overlap
from transfer_vs_relearning.corpora.vngrs.mc4_benchmark_overlap import AnchorSubstringIndex, benchmark_units


def rows(*texts):
    return [{"source_id": "test", "record_id": str(i), "text": t} for i, t in enumerate(texts)]


def test_long_anchor_is_candidate_only_until_whole_pattern_matches():
    idx = AnchorSubstringIndex(rows("A long shared beginning with an exact ending.",
                                   "A long shared beginning with a different ending."), anchor_characters=8)
    assert idx.first_match("A long shared beginning but neither ending.") is None
    found = idx.first_match("Prefix A long shared beginning with a different ending. Suffix")
    assert found["references"][0]["record_id"] == "1"


def test_unicode_whitespace_and_word_edges():
    idx = AnchorSubstringIndex(rows("İzmir güzel."))
    assert idx.first_match("Başlık: İZMİR\n\tGÜZEL. Son.") is not None
    assert idx.first_match("Başlıkizmir güzel.") is None
    idx = AnchorSubstringIndex(rows("şehir"))
    assert idx.first_match("şehirler") is None
    assert idx.first_match("bir şehir vardır") is not None


def test_suffix_fail_links_and_duplicate_text_references():
    idx = AnchorSubstringIndex(rows("x abc", "abc", "ABC"), anchor_characters=3)
    found = idx.first_match("prefix abc suffix")
    assert len(found["references"]) == 2
    assert idx.first_match("prefix x abc suffix") is not None


def test_empty_and_duplicate_identity_rejected():
    with pytest.raises(ValueError, match="nonempty"):
        AnchorSubstringIndex([])
    with pytest.raises(ValueError, match="empty"):
        AnchorSubstringIndex(rows("   "))
    with pytest.raises(ValueError, match="duplicate"):
        AnchorSubstringIndex(rows("a") * 2)


def test_raw_benchmark_extractors_include_both_grammar_sentences_and_hs_candidates():
    units = benchmark_units({"sentence_good": "iyi cümle", "sentence_bad": "kötü cümle"},
                            dataset="turblimp", source_id="t", record_id="0")
    assert [x["text"] for x in units] == ["iyi cümle", "kötü cümle"]
    units = benchmark_units({"ctx": "A person", "endings": ["runs", "swims", "reads", "writes"]},
                            dataset="hellaswag", source_id="h", record_id="0")
    assert len(units) == 5 and units[2]["text"] == "A person swims"
    with pytest.raises(ValueError, match="schema"):
        benchmark_units({"ctx": "A person", "endings": ["runs"]}, dataset="hellaswag", source_id="h", record_id="0")


def test_anchor_automaton_matches_independent_naive_search():
    rng = random.Random(42)
    alphabet = "abc ç ._"
    for _ in range(150):
        patterns = ["".join(rng.choice(alphabet) for _ in range(rng.randint(1, 18))).strip() or "a"
                    for _ in range(12)]
        text = "".join(rng.choice(alphabet) for _ in range(180))
        normalized = normalize_overlap(text)
        expected = False
        for pattern in patterns:
            pattern = normalize_overlap(pattern)
            start = normalized.find(pattern)
            while start != -1:
                end = start + len(pattern)
                left = start == 0 or not (pattern[0].isalnum() or pattern[0] == "_") or not (normalized[start-1].isalnum() or normalized[start-1] == "_")
                right = end == len(normalized) or not (pattern[-1].isalnum() or pattern[-1] == "_") or not (normalized[end].isalnum() or normalized[end] == "_")
                if left and right:
                    expected = True
                    break
                start = normalized.find(pattern, start+1)
        index = AnchorSubstringIndex(rows(*patterns), anchor_characters=4)
        assert (index.first_match(text) is not None) == expected
