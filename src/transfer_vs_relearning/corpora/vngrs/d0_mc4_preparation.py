"""Bounded mC4 qualification over preserved VNGRS bytes; no training or split."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .d0_audit import D0Document, _REGEX_GROUPS, human_review_sample_with_stratum_floor
from .d0_bundle import write_d0_failure
from .d0_review import build_review_packet, decision_template, review_packet_sha256
from .metadata import canonical_json_sha256
from .parquet_loader_v3 import load_verified_parquet_documents_v3


def _normalize(value: str) -> str:
    # Unicode casefold of Turkish capital İ creates i + combining dot.
    return unicodedata.normalize("NFC", value).casefold().replace("i\u0307", "i")


def _write(root: Path, relative: str, value: Any, *, jsonl: bool = False) -> dict:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in value)
               if jsonl else json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if len(payload) > 1024 * 1024:
        raise ValueError("compact mC4 artifact exceeds 1 MiB")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)
    return {"path": relative, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def run_mc4_preparation(
    source_root: str | Path, output_root: str | Path, objects: Iterable[Any],
    *, facts: Iterable[Mapping[str, Any]], expected_documents: int = 5_317_204,
    expected_utf8_bytes: int = 14_195_860_459, review_documents: int = 64,
    execution_enabled: bool = False,
    document_loader: Callable = load_verified_parquet_documents_v3,
) -> dict:
    """Persist diagnostics before applying paired-contamination/encoding gates."""
    if not execution_enabled:
        raise ValueError("mC4 preparation is execution-disabled")
    root = Path(output_root)
    if root.exists():
        raise ValueError("mC4 preparation requires a fresh output root")
    by_subject: dict[str, list[dict]] = defaultdict(list)
    seen = set()
    for item in facts:
        row = dict(item)
        if row["fact_id"] in seen or not row["subject"] or not row["answers"]:
            raise ValueError("fact identity/answer registry invalid")
        if not all(isinstance(a, str) and a for a in row["answers"]):
            raise ValueError("empty/non-string fact answer")
        seen.add(row["fact_id"])
        by_subject[row["subject"]].append(row)
    if not seen:
        raise ValueError("fact registry is empty")
    try:
        all_documents = document_loader(source_root, tuple(objects), execution_enabled=True)
        documents = [row for row in all_documents if row.corpus == "mc4"]
        del all_documents
        if len(documents) != expected_documents:
            raise ValueError("exact mc4 document count drift")
        regex = Counter()
        hashes = Counter()
        total_bytes = exact_subject = normalized_subject = exact_pairs = normalized_pairs = 0
        examples = []
        normalized_subjects = {s: _normalize(s) for s in by_subject}
        for row in documents:
            total_bytes += len(row.text.encode("utf-8"))
            normalized = _normalize(row.text)
            hashes[hashlib.sha256(normalized.encode()).hexdigest()] += 1
            for name, pattern in _REGEX_GROUPS.items():
                regex[name] += bool(pattern.search(row.text))
            for subject, linked_facts in by_subject.items():
                raw_hit = subject in row.text
                norm_hit = normalized_subjects[subject] in normalized
                exact_subject += raw_hit
                normalized_subject += norm_hit
                if not norm_hit:
                    continue
                for fact in linked_facts:
                    raw_pair = raw_hit and any(a in row.text for a in fact["answers"])
                    norm_pair = any(_normalize(a) in normalized for a in fact["answers"])
                    exact_pairs += raw_pair
                    normalized_pairs += norm_pair
                    if (raw_pair or norm_pair) and len(examples) < 64:
                        examples.append({"stable_document_id": row.stable_document_id,
                                         "fact_id": fact["fact_id"], "relation": fact["relation"],
                                         "exact": raw_pair, "normalized": norm_pair})
        if total_bytes != expected_utf8_bytes:
            raise ValueError("exact mc4 UTF-8 byte count drift")
        blocked = bool(exact_pairs or normalized_pairs or regex["invalid_encoding"])
        audit = {"status": "BLOCKED" if blocked else "AUDIT_COMPLETE", "corpus": "mc4",
                 "documents": len(documents), "utf8_bytes": total_bytes,
                 "regex_document_counts": dict(regex),
                 "exact_subject_pairs": exact_subject, "normalized_subject_pairs": normalized_subject,
                 "exact_document_fact_pairs": exact_pairs, "normalized_document_fact_pairs": normalized_pairs,
                 "fact_registry_count": len(seen), "subject_registry_count": len(by_subject),
                 "paired_examples": examples, "example_cap": 64,
                 "normalized_duplicate_groups": sum(n > 1 for n in hashes.values()),
                 "documents_in_duplicate_groups": sum(n for n in hashes.values() if n > 1),
                 "blocking_rule": "paired_subject_answer_or_invalid_encoding; answer-only is nonblocking"}
        ledger = [_write(root, "reports/mc4_audit.json", audit)]
        if blocked:
            raise ValueError("mC4 paired-contamination/encoding audit blocked")
        sample = human_review_sample_with_stratum_floor(documents, sample_size=review_documents)
        packet = build_review_packet(documents, sample)
        state = {"status": "AWAITING_HUMAN_REVIEW", "corpus": "mc4", "documents": len(documents),
                 "utf8_bytes": total_bytes, "review_count": len(packet),
                 "review_packet_sha256": review_packet_sha256(packet),
                 "sample_sha256": canonical_json_sha256(sample),
                 "split_created": False, "ready_to_train": False, "training": False}
        ledger += [_write(root, "reports/human_review_packet.jsonl", packet, jsonl=True),
                   _write(root, "reports/human_review_sample.jsonl", sample, jsonl=True),
                   _write(root, "reports/human_review_decision_template.jsonl", decision_template(packet), jsonl=True),
                   _write(root, "control/state.json", state)]
        manifest = _write(root, "manifests/output_manifest.json", ledger)
        _write(root, "control/final_audit.json", {"status": "PASS", "manifest": manifest,
                                                 "state": state["status"], "ready_to_train": False})
        return state
    except Exception as exc:
        write_d0_failure(root, phase="mc4_qualification", error=exc)
        raise
