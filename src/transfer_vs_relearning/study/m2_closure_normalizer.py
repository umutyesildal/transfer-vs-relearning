"""Offline comparison helpers; callers must supply independently frozen bindings.

No raw-result adapter or full eval-v2 verdict is implemented here. A matching label
alone cannot establish comparability: the explicit contract binds source payloads,
checkpoints and the measurement method before any arithmetic is allowed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
import math
import re
from typing import Any, Iterable, Mapping

_STATUSES = {"complete", "missing", "failed_pre_scoring", "partial_invalid", "not_in_contract"}
_ROLES = {"gate", "diagnostic"}
_ARMS = ("M2-A", "M2-B")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_UNKNOWN = {"unknown", "none", "null", "unresolved", "pending"}
WIKITEXT_DELTA_BPB_MAX = math.log2(1.25)
METHOD_FIELDS = (
    "evaluator_id", "evaluator_revision", "task_revision", "task_config_sha256",
    "dataset_revision", "tokenizer_sha256", "preprocessing_sha256",
    "scored_sample_ids_sha256", "sequence_policy", "context_length", "precision",
    "denominator", "denominator_unit", "unit", "direction", "role",
)
_HASH_FIELDS = (
    "source_sha256", "checkpoint_sha256", "parent_checkpoint_sha256",
    "task_config_sha256", "tokenizer_sha256", "preprocessing_sha256",
    "scored_sample_ids_sha256",
)
_CORE_FIELDS = ("model", "state", "arm", "metric", "direction", "role")


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value.strip().lower() in _UNKNOWN:
        raise ValueError(f"{name} requires a known non-empty string")
    return value


def _hash(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{name} requires a lowercase SHA-256 identity")
    return value


def _positive_integer(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class MetricObservation:
    model: str
    state: str
    arm: str
    parent: str | None
    metric: str
    direction: str
    evaluator_id: str | None
    task_revision: str | None
    dataset_revision: str | None
    sequence_policy: str | None
    denominator: int | None
    unit: str | None
    value: float | None
    status: str
    role: str
    source_path: str | None
    source_sha256: str | None
    model_revision: str | None
    checkpoint_id: str | None
    checkpoint_sha256: str | None
    parent_state_id: str | None
    parent_checkpoint_sha256: str | None
    evaluator_revision: str | None
    task_config_sha256: str | None
    tokenizer_sha256: str | None
    preprocessing_sha256: str | None
    scored_sample_ids_sha256: str | None
    context_length: int | None
    precision: str | None
    denominator_unit: str | None

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "MetricObservation":
        names = {field.name for field in fields(cls)}
        missing = names - row.keys()
        if missing:
            raise ValueError(f"missing metric fields: {', '.join(sorted(missing))}")
        if row["status"] not in _STATUSES or row["role"] not in _ROLES:
            raise ValueError("unknown metric status or role")
        for name in _CORE_FIELDS:
            _text(row[name], name)
        if row["arm"] not in {"M0", "M1", *_ARMS}:
            raise ValueError("unknown arm")
        if not row["state"].startswith(row["arm"] + "/"):
            raise ValueError("state/arm mismatch")
        complete = row["status"] == "complete"
        for name in names - {*_CORE_FIELDS, "status", "value"}:
            value = row[name]
            if value is None and not complete:
                continue
            if name in _HASH_FIELDS:
                _hash(value, name)
            elif name in {"denominator", "context_length"}:
                _positive_integer(value, name)
            else:
                _text(value, name)
        if row["checkpoint_id"] is not None and row["checkpoint_id"] != row["state"].split("/", 1)[1]:
            raise ValueError("state/checkpoint_id mismatch")
        if row["parent"] != row["parent_state_id"]:
            raise ValueError("parent identity fields disagree")
        value = row["value"]
        if complete:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("complete metric value must be a finite number")
            if row["metric"] == "wikitext_bpb" and value < 0:
                raise ValueError("WikiText BPB cannot be negative")
        elif value is not None:
            raise ValueError("non-complete metric must have a null value")
        return cls(**{name: (float(value) if name == "value" and value is not None else row[name]) for name in names})


def _validated(row: Mapping[str, Any] | MetricObservation) -> MetricObservation:
    return MetricObservation.from_mapping(asdict(row) if isinstance(row, MetricObservation) else row)


@dataclass(frozen=True)
class ComparisonContract:
    """Expected identities obtained independently of the rows being compared.

    ``method`` includes all METHOD_FIELDS. Its preprocessing and scored-sample
    digests must come from verified run evidence, not be invented by an adapter.
    """
    model: str
    model_revision: str
    parent_state: str
    child_state: str
    parent_source_sha256: str
    child_source_sha256: str
    parent_checkpoint_sha256: str
    child_checkpoint_sha256: str
    method: Mapping[str, Any]

    def validate(self) -> None:
        _text(self.model, "contract.model")
        _text(self.model_revision, "contract.model_revision")
        if self.parent_state != "M1/epoch-036":
            raise ValueError("primary parent must be frozen M1/epoch-036")
        if self.child_state not in {f"{arm}/update-762" for arm in _ARMS}:
            raise ValueError("primary child must be a frozen M2 update-762 endpoint")
        for name in ("parent_source_sha256", "child_source_sha256", "parent_checkpoint_sha256", "child_checkpoint_sha256"):
            _hash(getattr(self, name), "contract." + name)
        if set(self.method) != set(METHOD_FIELDS):
            raise ValueError("contract method fields incomplete or unexpected")
        for name, value in self.method.items():
            if name in _HASH_FIELDS:
                _hash(value, "contract." + name)
            elif name in {"context_length", "denominator"}:
                _positive_integer(value, "contract." + name)
            else:
                _text(value, "contract." + name)
        expected = {"evaluator_id": "official_harness", "unit": "bits_per_byte", "denominator_unit": "bytes", "direction": "retention", "role": "gate"}
        if any(self.method[name] != value for name, value in expected.items()):
            raise ValueError("contract is not an official Harness WikiText primary method")


def normalize_observations(rows: Iterable[Mapping[str, Any] | MetricObservation]) -> list[dict[str, Any]]:
    normalized = [_validated(row) for row in rows]
    seen: set[tuple[str, str, str, str]] = set()
    for row in normalized:
        key = (row.model, row.state, row.metric, row.direction)
        if key in seen:
            raise ValueError(f"duplicate metric key: {key}")
        seen.add(key)
    return [asdict(row) for row in normalized]


def compare_wikitext_primary(
    parent: Mapping[str, Any] | MetricObservation,
    child: Mapping[str, Any] | MetricObservation,
    *,
    contract: ComparisonContract,
) -> dict[str, Any]:
    """Return a nullable gate, checking contract identity before arithmetic.

    The strict frozen rule is evaluated as child BPB <= parent BPB + log2(1.25),
    without an epsilon relaxation. ``delta`` is ordinary floating subtraction.
    Malformed input raises ValueError; well-formed but incompatible evidence yields
    not_comparable with no delta, ratio or gate verdict.
    """
    contract.validate()
    left, right = _validated(parent), _validated(child)
    reasons: list[str] = []
    for label, row, expected_state, expected_source, expected_checkpoint in (
        ("parent", left, contract.parent_state, contract.parent_source_sha256, contract.parent_checkpoint_sha256),
        ("child", right, contract.child_state, contract.child_source_sha256, contract.child_checkpoint_sha256),
    ):
        expected = {"model": contract.model, "model_revision": contract.model_revision,
                    "state": expected_state, "source_sha256": expected_source,
                    "checkpoint_sha256": expected_checkpoint, "metric": "wikitext_bpb"}
        for field, value in expected.items():
            if getattr(row, field) != value:
                reasons.append(f"{label}_{field}_binding_mismatch")
        for field, value in contract.method.items():
            if getattr(row, field) != value:
                reasons.append(f"{label}_{field}_method_mismatch")
        if row.status != "complete":
            reasons.append(f"{label}_observation_incomplete")
    if right.parent_state_id != left.state or right.parent_checkpoint_sha256 != left.checkpoint_sha256:
        reasons.append("parent_artifact_binding_mismatch")
    delta = ratio = cutoff = None
    gate_status = None
    if not reasons:
        assert left.value is not None and right.value is not None
        delta = right.value - left.value
        cutoff = left.value + WIKITEXT_DELTA_BPB_MAX
        try:
            ratio = 2.0 ** delta
        except OverflowError:
            reasons.append("numeric_range_exceeded")
        if not reasons:
            gate_status = "PASS" if right.value <= cutoff else "FAIL"
        else:
            delta = ratio = cutoff = None
    return {
        "metric": "wikitext_bpb", "comparison_status": "not_comparable" if reasons else "comparable",
        "reasons": reasons, "parent_value": left.value, "child_value": right.value,
        "delta": delta, "delta_bpb": delta, "threshold": WIKITEXT_DELTA_BPB_MAX,
        "maximum_child_bpb": cutoff, "byte_ppl_ratio": ratio, "gate_status": gate_status,
        "unit": "bits_per_byte", "role": "gate",
    }


def build_both_arm_schema(
    rows: Iterable[Mapping[str, Any] | MetricObservation], *, model: str,
    metrics: Iterable[str], endpoint_states: Mapping[str, str],
    metric_specs: Mapping[str, Mapping[str, str]],
) -> list[dict[str, Any]]:
    """Cover both arms without discarding extra evidence or inventing metric roles."""
    _text(model, "model")
    requested = tuple(metrics)
    if not requested or len(set(requested)) != len(requested):
        raise ValueError("metrics must be non-empty and unique")
    if set(endpoint_states) != set(_ARMS):
        raise ValueError("endpoint_states requires exactly M2-A and M2-B")
    for arm, state in endpoint_states.items():
        if state != f"{arm}/update-762":
            raise ValueError("endpoint_states must bind the frozen update-762 endpoints")
    if set(metric_specs) != set(requested):
        raise ValueError("metric_specs must cover every requested metric exactly")
    for metric in requested:
        _text(metric, "metric")
        spec = metric_specs[metric]
        if set(spec) != {"role", "direction"} or spec["role"] not in _ROLES:
            raise ValueError("metric specification requires explicit role and direction")
        _text(spec["direction"], "metric direction")
    normalized = normalize_observations(rows)
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for row in normalized:
        arm, metric = row["arm"], row["metric"]
        if row["model"] != model or arm not in _ARMS or row["state"] != endpoint_states[arm] or metric not in requested:
            raise ValueError("input row outside the requested endpoint/metric scope")
        if any(row[field] != value for field, value in metric_specs[metric].items()):
            raise ValueError("input row disagrees with metric specification")
        key = (arm, metric)
        if key in by_key:
            raise ValueError("duplicate arm/state metric rows")
        by_key[key] = row
    output = []
    for arm in _ARMS:
        for metric in requested:
            row = by_key.get((arm, metric))
            if row is None:
                row = {field.name: None for field in fields(MetricObservation)}
                row.update(model=model, state=endpoint_states[arm], arm=arm, metric=metric,
                           checkpoint_id="update-762", value=None, status="missing", **metric_specs[metric])
                row = asdict(_validated(row))
            output.append({**row, "comparison_status": row["status"]})
    return output
