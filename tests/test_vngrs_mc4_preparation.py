import json
import pytest

from transfer_vs_relearning.corpora.vngrs.d0_audit import D0Document
from transfer_vs_relearning.corpora.vngrs.d0_mc4_preparation import run_mc4_preparation
from transfer_vs_relearning.corpora.vngrs.metadata import FROZEN_SELECTED_SHARD_PATHS


def docs(text="Bursa kentinde çalışan doktorlar üzerine yeterince uzun bir Türkçe yazı."):
    return [D0Document(f"mc4-{i}", FROZEN_SELECTED_SHARD_PATHS[(i % 4) * 8], "mc4", text + str(i))
            for i in range(8)] + [D0Document("oscar-0", FROZEN_SELECTED_SHARD_PATHS[0], "oscar", "Exclude me")]


FACTS = [{"fact_id": "synthetic-born", "subject": "Sentetik Kişi",
          "relation": "born_in", "answers": ["Bursa", "Bursa"]}]


def run(tmp_path, rows, **kwargs):
    return run_mc4_preparation(
        tmp_path / "source", tmp_path / "output", [], facts=FACTS,
        expected_documents=8,
        expected_utf8_bytes=sum(len(r.text.encode()) for r in rows if r.corpus == "mc4"),
        review_documents=4, execution_enabled=True,
        document_loader=lambda *args, **kw: rows, **kwargs,
    )


def test_answer_only_is_not_contamination_and_review_covers_quartiles(tmp_path):
    result = run(tmp_path, docs())
    assert result["status"] == "AWAITING_HUMAN_REVIEW"
    assert result["ready_to_train"] is False and result["split_created"] is False
    samples = [json.loads(line) for line in (tmp_path / "output/reports/human_review_sample.jsonl").open()]
    assert {r["shard_quartile"] for r in samples} == {0, 1, 2, 3}
    audit = json.loads((tmp_path / "output/reports/mc4_audit.json").read_text())
    assert audit["documents"] == 8 and audit["normalized_document_fact_pairs"] == 0


@pytest.mark.parametrize("text", ["Sentetik Kişi Bursa'da doğdu.", "SENTETİK KİŞİ BURSA'da doğdu.", "Hatalı karakter \ufffd içerir."])
def test_contamination_or_invalid_encoding_blocks_before_review_and_persists_audit(tmp_path, text):
    with pytest.raises(ValueError, match="audit blocked"):
        run(tmp_path, docs(text))
    assert (tmp_path / "output/reports/mc4_audit.json").exists()
    assert (tmp_path / "output/control/d0_failure.json").exists()
    assert not (tmp_path / "output/reports/human_review_packet.jsonl").exists()


def test_wrong_source_count_refuses_pass(tmp_path):
    with pytest.raises(ValueError, match="document count"):
        run(tmp_path, docs()[:-2])
    assert not (tmp_path / "output/control/final_audit.json").exists()


def test_execution_disabled_and_existing_root_untouched(tmp_path):
    with pytest.raises(ValueError, match="execution-disabled"):
        run_mc4_preparation(tmp_path, tmp_path / "unused", [], facts=FACTS)
    assert not (tmp_path / "unused").exists()
    (tmp_path / "output").mkdir()
    (tmp_path / "output/preserved").write_text("keep")
    with pytest.raises(ValueError, match="fresh"):
        run(tmp_path, docs())
    assert (tmp_path / "output/preserved").read_text() == "keep"
