"""Frozen narrow selection plus split; never authorizes tokenization or training."""
from pathlib import Path
import json
import hashlib
import os
from collections import Counter

from .d0_audit import exact_heldout_split
from .d0_bundle import write_d0_failure
from .d0_mc4_preparation import _write, _normalize, run_mc4_preparation
from .metadata import canonical_json_sha256
from .mc4_quality_filter import quality_reasons, POLICY_VERSION, RULE_IDS
from .parquet_loader_v3 import load_verified_parquet_documents_v3


def _jsonl(root, name, rows):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    h = hashlib.sha256()
    size = 0
    with tmp.open("xb") as out:
        for row in rows:
            b = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode()
            out.write(b)
            h.update(b)
            size += len(b)
    os.replace(tmp, path)
    return {"path": name, "bytes": size, "sha256": h.hexdigest()}


def run_mc4_filtered_preparation(
    source_root, output_root, objects, *, facts, excluded_ids,
    expected_documents=5_317_204, expected_utf8_bytes=14_195_860_459,
    heldout_documents=10_000, review_documents=64,
    max_removed_fraction=0.10, execution_enabled=False,
    document_loader=load_verified_parquet_documents_v3,
):
    if not execution_enabled:
        raise ValueError("filtered preparation is execution-disabled")
    root = Path(output_root)
    if root.exists():
        raise ValueError("filtered preparation requires fresh output")
    ids = tuple(excluded_ids)
    if len(ids) != 4 or len(set(ids)) != 4:
        raise ValueError("requires four unique predecessor exclusion IDs")
    try:
        rows = document_loader(source_root, tuple(objects), execution_enabled=True)
        selected = [d for d in rows if d.corpus == "mc4"]
        del rows
        total_bytes = sum(len(d.text.encode()) for d in selected)
        if len(selected) != expected_documents or total_bytes != expected_utf8_bytes:
            raise ValueError("source count/byte drift")
        ids_set = set(ids)
        predecessor = [d for d in selected if d.stable_document_id in ids_set]
        if len(predecessor) != 4 or {d.stable_document_id for d in predecessor} != ids_set:
            raise ValueError("predecessor exclusion drift")
        baseline_bytes = total_bytes - sum(len(d.text.encode()) for d in predecessor)
        baseline_count = len(selected) - 4
        retained, reasons, removed_examples = [], Counter({x: 0 for x in RULE_IDS}), []
        removed_count = removed_bytes = 0
        def decisions():
            nonlocal removed_count, removed_bytes
            for d in selected:
                if d.stable_document_id in ids_set:
                    continue
                hits = quality_reasons(d.text)
                if not hits:
                    retained.append(d)
                    continue
                byte_count = len(d.text.encode())
                removed_count += 1
                removed_bytes += byte_count
                reasons.update(hits)
                rank = hashlib.sha256((POLICY_VERSION + "|removed|42|" + d.stable_document_id).encode()).hexdigest()
                removed_examples.append((rank, {"stable_document_id": d.stable_document_id,
                    "reasons": hits, "text_sha256": hashlib.sha256(d.text.encode()).hexdigest(),
                    "text_utf8_bytes": byte_count, "excerpt": d.text[:2000],
                    "excerpt_truncated": len(d.text) > 2000}))
                removed_examples.sort(key=lambda x: (x[0], x[1]["stable_document_id"]))
                del removed_examples[16:]
                yield {"stable_document_id": d.stable_document_id, "reasons": hits,
                       "utf8_bytes": byte_count}
        ledger = [_jsonl(root, "selection/rejected_document_ids.jsonl", decisions())]
        del selected, predecessor
        report = {"policy_version": POLICY_VERSION, "rule_document_counts": dict(reasons),
            "multi_rule_counts_may_overlap": True, "source_documents": expected_documents,
            "source_utf8_bytes": total_bytes, "predecessor_excluded_ids": sorted(ids),
            "before_quality_documents": baseline_count, "before_quality_utf8_bytes": baseline_bytes,
            "quality_removed_documents": removed_count, "quality_removed_utf8_bytes": removed_bytes,
            "removed_document_fraction": removed_count / baseline_count,
            "removed_byte_fraction": removed_bytes / baseline_bytes,
            "max_removed_fraction": max_removed_fraction,
            "retained_documents": len(retained), "retained_utf8_bytes": baseline_bytes - removed_bytes,
            "source_mutated": False, "human_review_complete": False,
            "all_quality_noise_removed": False}
        ledger += [_write(root, "reports/filter_audit.json", report),
                   _write(root, "reports/removed_review_packet.jsonl", [x[1] for x in removed_examples], jsonl=True)]
        if max(report["removed_document_fraction"], report["removed_byte_fraction"]) > max_removed_fraction:
            raise ValueError("precommitted quality-removal fraction guard exceeded")
        qualification = run_mc4_preparation(source_root, root / "qualification", (), facts=facts,
            expected_documents=len(retained), expected_utf8_bytes=report["retained_utf8_bytes"],
            review_documents=review_documents, execution_enabled=True,
            document_loader=lambda *a, **k: retained)
        split = exact_heldout_split(retained, heldout_documents=heldout_documents)
        # Stable IDs alone do not keep identical text out of train and held-out.
        held_ids = set(split["heldout_document_ids"])
        held_hashes = {hashlib.sha256(_normalize(d.text).encode()).hexdigest()
                       for d in retained if d.stable_document_id in held_ids}
        overlap_ids = {d.stable_document_id for d in retained
                       if d.stable_document_id not in held_ids
                       and hashlib.sha256(_normalize(d.text).encode()).hexdigest() in held_hashes}
        ledger.append(_jsonl(root, "splits/train_text_overlap_excluded_ids.jsonl",
                            ({"stable_document_id": x} for x in sorted(overlap_ids))))
        split["train_document_ids"] = [x for x in split["train_document_ids"] if x not in overlap_ids]
        if not split["train_document_ids"]:
            raise ValueError("normalized-text overlap exclusion emptied training pool")
        split["pre_overlap_input_document_ids_sha256"] = split["input_document_ids_sha256"]
        split["input_document_ids_sha256"] = canonical_json_sha256(sorted(
            split["train_document_ids"] + split["heldout_document_ids"]))
        split["train_count"] = len(split["train_document_ids"])
        split["train_text_overlap_excluded_count"] = len(overlap_ids)
        split["normalized_text_disjoint"] = True
        ledger.append(_jsonl(root, "splits/train_document_ids.jsonl",
                            ({"stable_document_id": x} for x in split["train_document_ids"])))
        ledger.append(_jsonl(root, "splits/heldout_document_ids.jsonl",
                            ({"stable_document_id": x} for x in split["heldout_document_ids"])))
        del split["train_document_ids"], split["heldout_document_ids"]
        ledger.append(_write(root, "splits/split_summary.json", split))
        q = root / "qualification/control/final_audit.json"
        ledger.append({"path": str(q.relative_to(root)), "bytes": q.stat().st_size,
                       "sha256": hashlib.sha256(q.read_bytes()).hexdigest()})
        state = {"status": "FILTERED_SPLIT_AWAITING_HUMAN_REVIEW", "ready_to_train": False,
            "policy_version": POLICY_VERSION, "split_created": True,
            "document_disjoint": True, "train_count": split["train_count"],
            "normalized_text_disjoint": True,
            "train_text_overlap_excluded_count": len(overlap_ids),
            "heldout_count": split["heldout_count"], "human_review_complete": False,
            "retained_review_count": review_documents, "removed_review_count": len(removed_examples),
            "review_packet_sha256": qualification["review_packet_sha256"],
            "evaluation_text_overlap_closed": False, "token_blocks_created": False,
            "training": False, "source_mutated": False}
        ledger.append(_write(root, "control/state.json", state))
        manifest = _write(root, "manifests/output_manifest.json", ledger)
        _write(root, "control/final_audit.json", {"status": "PASS", "manifest": manifest,
            "state": state["status"], "ready_to_train": False})
        return state
    except Exception as exc:
        write_d0_failure(root, phase="mc4_filtered_preparation", error=exc)
        raise
