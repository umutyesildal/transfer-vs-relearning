"""Prospective four-candidate exclusion; preserves raw source and prior failure."""
from pathlib import Path
import hashlib

from .d0_bundle import write_d0_failure
from .d0_mc4_preparation import _write, run_mc4_preparation
from .parquet_loader_v3 import load_verified_parquet_documents_v3


def run_mc4_quarantine_preparation(
    source_root, output_root, objects, *, facts, excluded_ids,
    expected_documents=5_317_204, expected_utf8_bytes=14_195_860_459,
    review_documents=64, execution_enabled=False,
    document_loader=load_verified_parquet_documents_v3,
):
    if not execution_enabled:
        raise ValueError("quarantine preparation is execution-disabled")
    root = Path(output_root)
    if root.exists():
        raise ValueError("quarantine output root must be fresh")
    ids = tuple(excluded_ids)
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("exclusion IDs must be nonempty and unique")
    try:
        documents = document_loader(source_root, tuple(objects), execution_enabled=True)
        selected = [d for d in documents if d.corpus == "mc4"]
        del documents
        if len(selected) != expected_documents:
            raise ValueError("source document count drift")
        total_bytes = sum(len(d.text.encode()) for d in selected)
        if total_bytes != expected_utf8_bytes:
            raise ValueError("source UTF-8 byte count drift")
        excluded_set = set(ids)
        excluded = [d for d in selected if d.stable_document_id in excluded_set]
        if len(excluded) != len(ids) or {d.stable_document_id for d in excluded} != excluded_set:
            raise ValueError("excluded document identity/count drift")
        # Save whole texts, not truncated excerpts; the compact evidence bound fails closed.
        evidence = [{"stable_document_id": d.stable_document_id, "text": d.text,
                     "utf8_bytes": len(d.text.encode()),
                     "text_sha256": hashlib.sha256(d.text.encode()).hexdigest(),
                     "reason": "subject_answer_cooccurrence_candidate_semantics_unresolved"}
                    for d in sorted(excluded, key=lambda d: d.stable_document_id)]
        ledger = [_write(root, "evidence/excluded_documents.jsonl", evidence, jsonl=True)]
        excluded_bytes = sum(r["utf8_bytes"] for r in evidence)
        retained = [d for d in selected if d.stable_document_id not in excluded_set]
        del selected, excluded
        selection = {"source_documents": expected_documents, "source_utf8_bytes": total_bytes,
                     "excluded_document_ids": sorted(ids), "excluded_documents": len(ids),
                     "excluded_utf8_bytes": excluded_bytes,
                     "retained_documents": len(retained),
                     "retained_utf8_bytes": total_bytes - excluded_bytes,
                     "source_mutated": False, "confirmed_factual_leakage": False,
                     "semantic_leakage_status": "NOT_ADJUDICATED"}
        ledger.append(_write(root, "evidence/selection.json", selection))
        state = run_mc4_preparation(
            source_root, root / "qualification", (), facts=facts,
            expected_documents=expected_documents - len(ids),
            expected_utf8_bytes=total_bytes - excluded_bytes,
            review_documents=review_documents, execution_enabled=True,
            document_loader=lambda *a, **k: retained,
        )
        final = root / "qualification/control/final_audit.json"
        ledger.append({"path": str(final.relative_to(root)), "bytes": final.stat().st_size,
                       "sha256": hashlib.sha256(final.read_bytes()).hexdigest()})
        manifest = _write(root, "manifests/output_manifest.json", ledger)
        _write(root, "control/final_audit.json", {
            "status": "PASS", "manifest": manifest, "state": state["status"],
            "ready_to_train": False, "source_mutated": False,
        })
        return {**state, "selection": selection, "qualification_root": "qualification"}
    except Exception as exc:
        write_d0_failure(root, phase="mc4_quarantine_preparation", error=exc)
        raise
