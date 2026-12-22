import json
import pytest
from transfer_vs_relearning.corpora.vngrs.mc4_token_preparation import (
    stream_general_blocks, whole_text_overlap_report, evaluation_document_hashes)
from transfer_vs_relearning.data.qwen_pre_m2 import materialize_generic_blocks_with_audit


class Tok:
    eos_token_id = 99
    def encode(self, text, add_special_tokens=False):
        assert add_special_tokens is False
        return [ord(c) % 50 for c in text]


def test_identical_token_budget_and_eos_policy_to_existing_reference(tmp_path):
    rows = [{"stable_document_id": str(i), "text": "Merhaba Türkçe" + str(i)} for i in range(9)]
    expected, ref = materialize_generic_blocks_with_audit(rows, Tok(), block_size=8, total_blocks=6)
    out = tmp_path / "train.jsonl"
    got = stream_general_blocks(rows, Tok(), path=out, block_size=8, total_blocks=6, execution_enabled=True)
    records = [json.loads(s) for s in out.read_text().splitlines()]
    assert [r["input_ids"] for r in records] == expected
    assert all(r["arm"] == "m2_a" for r in records)
    assert got["tokens"] == 48 and got["consumed_documents"] == ref["consumed_documents"]
    assert got["discarded_tail_tokens"] == ref["discarded_tail_tokens"]
    assert got["corpus_cycling"] is False and got["training"] is False
    with pytest.raises(ValueError, match="fresh"):
        stream_general_blocks(rows, Tok(), path=out, execution_enabled=True)


def test_short_source_never_publishes_success(tmp_path):
    out = tmp_path / "train.jsonl"
    with pytest.raises(ValueError, match="required"):
        stream_general_blocks([{"stable_document_id": "a", "text": "abc"}], Tok(),
                              path=out, block_size=512, total_blocks=3, execution_enabled=True)
    assert not out.exists()


def test_execution_disabled_without_writes(tmp_path):
    out = tmp_path / "train.jsonl"
    with pytest.raises(ValueError, match="execution-disabled"):
        stream_general_blocks([], Tok(), path=out)
    assert not list(tmp_path.iterdir())


def test_overlap_is_precise_about_scope_and_normalization():
    r = whole_text_overlap_report(
        [{"stable_document_id": "one", "text": "İZMİR"},
         {"stable_document_id": "two", "text": "prefix İzmir suffix"}],
        [{"source_id": "eval", "record_id": "x", "text": "izmir"}])
    assert r["matched_documents"] == 1 and r["matches"][0]["stable_document_id"] == "one"
    assert r["evaluation_text_overlap_closed"] is False
    assert r["substring_overlap_checked"] is False
    with pytest.raises(ValueError, match="empty"):
        evaluation_document_hashes([])
