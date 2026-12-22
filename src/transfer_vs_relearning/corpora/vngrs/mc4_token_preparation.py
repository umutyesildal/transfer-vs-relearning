"""Local-qualified primitives for prospective mc4 CPU packing; no external execution."""
import hashlib
import json
from pathlib import Path
from .d0_mc4_preparation import _normalize
from ...pipeline.m2_block_streaming import stream_validation_file


def evaluation_document_hashes(rows):
    """Normalized whole-text identity only; does not establish substring/near overlap."""
    result = {}
    seen = set()
    for row in rows:
        key = (row["source_id"], row["record_id"])
        if key in seen or not row["text"].strip():
            raise ValueError("evaluation identity duplicate or empty text")
        seen.add(key)
        digest = hashlib.sha256(_normalize(row["text"]).encode()).hexdigest()
        result.setdefault(digest, []).append({"source_id": key[0], "record_id": key[1]})
    if not seen:
        raise ValueError("evaluation registry must not be empty")
    return result


def whole_text_overlap_report(documents, evaluation_rows):
    """Report exact normalized whole-text matches, without claiming broad closure."""
    index = evaluation_document_hashes(evaluation_rows)
    matches = []
    scanned = 0
    for row in documents:
        scanned += 1
        digest = hashlib.sha256(_normalize(row["text"]).encode()).hexdigest()
        if digest in index:
            matches.append({"stable_document_id": row["stable_document_id"],
                            "evaluation_references": index[digest]})
    return {"scope": "normalized_whole_text_identity", "scanned_documents": scanned,
            "matched_documents": len(matches), "matches": matches,
            "substring_overlap_checked": False, "near_duplicate_overlap_checked": False,
            "evaluation_text_overlap_closed": False}


def stream_general_blocks(rows, tokenizer, *, path, arm="m2_a", block_size=512,
                          total_blocks=97_536, execution_enabled=False, progress=None):
    """Reuse frozen no-cycling packing, then bind generic arm labels atomically."""
    if not execution_enabled:
        raise ValueError("token packing is execution-disabled")
    path = Path(path)
    staging = path.with_name(path.name + ".generic-stage")
    temporary = path.with_name(path.name + ".tmp")
    if any(p.exists() for p in (path, staging, staging.with_suffix(staging.suffix + ".tmp"), temporary)):
        raise ValueError("token packing destination must be fresh")
    if arm not in {"m2_a", "shared_validation"}:
        raise ValueError("only generic adaptation and validation are allowed")
    if block_size <= 0 or total_blocks <= 0:
        raise ValueError("positive exact block budget required")
    def observed_rows():
        for i, row in enumerate(rows, 1):
            if progress is not None and (i == 1 or i % 1000 == 0):
                progress({"phase": "tokenizing", "consumed_documents": i})
            yield row
    audit = stream_validation_file(observed_rows(), tokenizer, path=staging,
                                   block_size=block_size, total_blocks=total_blocks)
    h = hashlib.sha256()
    count = 0
    with staging.open() as source, temporary.open("xb") as output:
        for line in source:
            row = json.loads(line)
            if row["block_index"] != count or len(row["input_ids"]) != block_size:
                raise ValueError("packed stream shape/index drift")
            if row["attention_mask"] != [1] * block_size:
                raise ValueError("packed stream attention-mask drift")
            if any(type(x) is not int or x < 0 for x in row["input_ids"]):
                raise ValueError("packed stream has invalid token IDs")
            row["arm"] = arm
            raw = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode()
            output.write(raw)
            h.update(raw)
            count += 1
    if count != total_blocks:
        raise ValueError("exact token budget drift")
    temporary.replace(path)
    # Stage is preserved as audit evidence; no deletion or resume is implicit.
    return {**audit, "arm": arm, "path": str(path), "sha256": h.hexdigest(),
            "bytes": path.stat().st_size, "tokens": count * block_size,
            "stage_preserved": str(staging), "synthetic_reexposure": False,
            "training": False}
