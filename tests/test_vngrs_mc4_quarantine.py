import json
import pytest
from transfer_vs_relearning.corpora.vngrs.d0_audit import D0Document
from transfer_vs_relearning.corpora.vngrs.d0_mc4_quarantine import run_mc4_quarantine_preparation
from transfer_vs_relearning.corpora.vngrs.metadata import FROZEN_SELECTED_SHARD_PATHS


def run(tmp_path, extra=False, excluded=("candidate",)):
    rows = [D0Document("candidate", FROZEN_SELECTED_SHARD_PATHS[0], "mc4",
                       "Sentetik Kişi Bursa hakkında metin.")]
    rows += [D0Document(str(i), FROZEN_SELECTED_SHARD_PATHS[i*8], "mc4",
                        "Normal uzun Türkçe doküman Bursa hakkında." + str(i)) for i in range(4)]
    if extra:
        rows[1] = D0Document("0", FROZEN_SELECTED_SHARD_PATHS[0], "mc4", "Sentetik Kişi Bursa")
    return run_mc4_quarantine_preparation(
        tmp_path, tmp_path / "out", (),
        facts=[{"fact_id": "f", "subject": "Sentetik Kişi", "answers": ["Bursa"], "relation": "born_in"}],
        excluded_ids=excluded, expected_documents=5,
        expected_utf8_bytes=sum(len(r.text.encode()) for r in rows),
        review_documents=4, execution_enabled=True, document_loader=lambda *a, **k: rows,
    )


def test_preserves_full_candidate_text_and_reaudits_retained_population(tmp_path):
    s = run(tmp_path)
    assert s["ready_to_train"] is False and s["documents"] == 4
    assert s["selection"]["semantic_leakage_status"] == "NOT_ADJUDICATED"
    evidence = json.loads((tmp_path / "out/evidence/excluded_documents.jsonl").read_text())
    assert evidence["text"] == "Sentetik Kişi Bursa hakkında metin."
    assert (tmp_path / "out/qualification/reports/human_review_packet.jsonl").exists()
    assert (tmp_path / "out/control/final_audit.json").exists()


def test_additional_match_still_blocks_and_is_not_automatically_excluded(tmp_path):
    with pytest.raises(ValueError, match="audit blocked"):
        run(tmp_path, extra=True)
    assert (tmp_path / "out/control/d0_failure.json").exists()
    assert not (tmp_path / "out/control/final_audit.json").exists()


def test_missing_or_duplicate_id_refuses_selection(tmp_path):
    with pytest.raises(ValueError, match="identity/count"):
        run(tmp_path, excluded=("absent",))
    with pytest.raises(ValueError, match="unique"):
        run(tmp_path / "other", excluded=("candidate", "candidate"))


def test_default_disabled_and_existing_evidence_preserved(tmp_path):
    with pytest.raises(ValueError, match="execution-disabled"):
        run_mc4_quarantine_preparation(tmp_path, tmp_path / "out", (), facts=[], excluded_ids=["id"])
    run(tmp_path)
    with pytest.raises(ValueError, match="fresh"):
        run(tmp_path)
    assert (tmp_path / "out/control/final_audit.json").exists()
