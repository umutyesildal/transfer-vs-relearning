import json
import pytest
from dataclasses import replace
from transfer_vs_relearning.corpora.vngrs.d0_audit import D0Document, exact_heldout_split
from transfer_vs_relearning.corpora.vngrs.metadata import FROZEN_SELECTED_SHARD_PATHS
from transfer_vs_relearning.corpora.vngrs.d0_mc4_filtered_preparation import run_mc4_filtered_preparation


def run(tmp, *, spam_count=1, extra_pair=False, duplicate_text=False):
    texts = ["Normal akıcı Türkçe haber ve açıklama metni." + str(i) for i in range(100)]
    texts += ["İstanbul escort reklamı." + str(i) for i in range(spam_count)]
    texts += ["Korunan kaynak aday doküman metni." + str(i) for i in range(4)]
    if extra_pair:
        texts[0] = "Sentetik Kişi Bursa'da doğdu."
    docs = [D0Document(str(i), FROZEN_SELECTED_SHARD_PATHS[(i % 4)*8], "mc4", t)
            for i, t in enumerate(texts)]
    if duplicate_text:
        split = exact_heldout_split(docs[:100], heldout_documents=10)
        held, train = map(int, (split["heldout_document_ids"][0], split["train_document_ids"][0]))
        docs[held] = replace(docs[held], text="Ortak Belge METNI, normal uzun ve temiz haber metni.")
        docs[train] = replace(docs[train], text="ortak belge metni, normal uzun ve temiz haber metni.")
    return run_mc4_filtered_preparation(tmp, tmp / "out", (),
        facts=[{"fact_id": "f", "subject": "Sentetik Kişi", "answers": ["Bursa"], "relation": "born_in"}],
        excluded_ids=[d.stable_document_id for d in docs[-4:]],
        expected_documents=len(docs), expected_utf8_bytes=sum(len(d.text.encode()) for d in docs),
        heldout_documents=10, review_documents=4, execution_enabled=True,
        document_loader=lambda *a, **k: docs)


def test_split_excludes_fixed_candidates_and_quality_rejections(tmp_path):
    s = run(tmp_path)
    assert s["ready_to_train"] is False and s["train_count"] == 90 and s["heldout_count"] == 10
    def ids(n):return {json.loads(x)["stable_document_id"] for x in (tmp_path / "out/splits" / n).read_text().splitlines()}
    train, held = ids("train_document_ids.jsonl"), ids("heldout_document_ids.jsonl")
    assert not train & held and train | held == {str(i) for i in range(100)}
    assert json.loads((tmp_path / "out/reports/filter_audit.json").read_text())["quality_removed_documents"] == 1
    assert (tmp_path / "out/control/final_audit.json").exists()
    with pytest.raises(ValueError, match="fresh"):
        run(tmp_path)


def test_removal_guard_stops_before_split_and_preserves_rejection_ledger(tmp_path):
    with pytest.raises(ValueError, match="fraction guard"):
        run(tmp_path, spam_count=20)
    assert (tmp_path / "out/selection/rejected_document_ids.jsonl").exists()
    assert (tmp_path / "out/reports/filter_audit.json").exists()
    assert not (tmp_path / "out/splits").exists()
    assert not (tmp_path / "out/control/final_audit.json").exists()


def test_pair_gate_remains_active_after_quality_filter(tmp_path):
    with pytest.raises(ValueError, match="audit blocked"):
        run(tmp_path, extra_pair=True)
    assert not (tmp_path / "out/splits").exists()


def test_execution_disabled_has_no_writes(tmp_path):
    with pytest.raises(ValueError, match="execution-disabled"):
        run_mc4_filtered_preparation(tmp_path, tmp_path / "out", (), facts=[], excluded_ids=[])
    assert not (tmp_path / "out").exists()


def test_normalized_duplicate_does_not_leak_across_split(tmp_path):
    s = run(tmp_path, duplicate_text=True)
    assert s["heldout_count"] == 10 and s["train_count"] == 89
    assert s["train_text_overlap_excluded_count"] == 1
    assert s["normalized_text_disjoint"] is True
    assert (tmp_path / "out/splits/train_text_overlap_excluded_ids.jsonl").stat().st_size > 0
