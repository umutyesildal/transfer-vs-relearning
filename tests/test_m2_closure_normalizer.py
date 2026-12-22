from dataclasses import fields, replace
import math

import pytest

from transfer_vs_relearning.study.m2_closure_normalizer import (
    ComparisonContract, METHOD_FIELDS, MetricObservation, WIKITEXT_DELTA_BPB_MAX,
    build_both_arm_schema, compare_wikitext_primary, normalize_observations,
)


def row(arm="M1", **changes):
    state = f"{arm}/epoch-036" if arm == "M1" else f"{arm}/update-762"
    value = dict(
        model="olmo", state=state, arm=arm, parent="M0/base" if arm == "M1" else "M1/epoch-036",
        metric="wikitext_bpb", direction="retention", evaluator_id="official_harness",
        task_revision="wikitext@1", dataset_revision="a" * 40, sequence_policy="rolling-v1",
        denominator=12345, denominator_unit="bytes", unit="bits_per_byte", value=1.2,
        status="complete", role="gate", source_path=f"/evidence/{arm}.json",
        source_sha256=("a" if arm == "M1" else "d") * 64, model_revision="b" * 40,
        checkpoint_id=state.split("/")[1], checkpoint_sha256=("b" if arm == "M1" else "c") * 64,
        parent_state_id="M0/base" if arm == "M1" else "M1/epoch-036",
        parent_checkpoint_sha256=("0" if arm == "M1" else "b") * 64,
        evaluator_revision="6d642546f4688648fced259eb3302efd36ece5af",
        task_config_sha256="e" * 64, tokenizer_sha256="f" * 64,
        preprocessing_sha256="1" * 64, scored_sample_ids_sha256="2" * 64,
        context_length=2048, precision="float16",
    )
    value.update(changes)
    return value


def contract(arm="M2-A"):
    parent, child = row(), row(arm)
    return ComparisonContract(
        model=parent["model"], model_revision=parent["model_revision"],
        parent_state=parent["state"], child_state=child["state"],
        parent_source_sha256=parent["source_sha256"], child_source_sha256=child["source_sha256"],
        parent_checkpoint_sha256=parent["checkpoint_sha256"], child_checkpoint_sha256=child["checkpoint_sha256"],
        method={name: parent[name] for name in METHOD_FIELDS},
    )


def compare(parent=None, child=None, arm="M2-A"):
    return compare_wikitext_primary(parent or row(), child or row(arm), contract=contract(arm))


def test_official_comparison_and_strict_adjacent_boundary():
    cutoff = 1.2 + WIKITEXT_DELTA_BPB_MAX
    for value, verdict in ((math.nextafter(cutoff, -math.inf), "PASS"), (cutoff, "PASS"), (math.nextafter(cutoff, math.inf), "FAIL")):
        result = compare(child=row("M2-A", value=value))
        assert result["comparison_status"] == "comparable"
        assert result["gate_status"] == verdict
        assert result["byte_ppl_ratio"] == pytest.approx(2 ** (value - 1.2))
    assert compare(child=row("M2-B", value=1.35), arm="M2-B")["delta_bpb"] == pytest.approx(0.15)


@pytest.mark.parametrize("field,value", [
    ("evaluator_id", "custom_512"), ("evaluator_revision", "other-revision"),
    ("task_revision", "other-task"), ("dataset_revision", "other-dataset"),
    ("task_config_sha256", "0" * 64), ("tokenizer_sha256", "0" * 64),
    ("preprocessing_sha256", "0" * 64), ("scored_sample_ids_sha256", "0" * 64),
    ("sequence_policy", "fixed512"), ("context_length", 512), ("precision", "bfloat16"),
    ("denominator", 999), ("denominator_unit", "tokens"), ("unit", "token_ppl"),
    ("direction", "factual"), ("role", "diagnostic"), ("model_revision", "different"),
    ("model", "qwen"), ("source_sha256", "0" * 64), ("checkpoint_sha256", "0" * 64),
    ("parent_checkpoint_sha256", "0" * 64),
])
def test_method_and_source_mismatches_never_receive_gate(field, value):
    result = compare(child=row("M2-A", **{field: value}))
    assert result["comparison_status"] == "not_comparable"
    assert result["reasons"]
    assert result["delta"] is result["byte_ppl_ratio"] is result["gate_status"] is None


def test_same_wrong_unit_on_both_rows_does_not_create_comparability():
    result = compare(row(unit="token_ppl"), row("M2-A", unit="token_ppl"))
    assert result["comparison_status"] == "not_comparable"
    bound = contract()
    with pytest.raises(ValueError, match="primary method"):
        compare_wikitext_primary(row(), row("M2-A"), contract=replace(bound, method={**bound.method, "unit": "token_ppl"}))


@pytest.mark.parametrize("field,value", [
    ("value", float("nan")), ("value", float("inf")), ("value", True), ("value", -0.01),
    ("denominator", 1.5), ("denominator", "12345"), ("denominator", 0), ("denominator", True),
    ("source_path", None), ("source_path", "unknown"), ("source_path", "  "),
    ("source_sha256", "invalid"), ("checkpoint_sha256", "unknown"),
    ("task_revision", None), ("model_revision", ""), ("preprocessing_sha256", None),
    ("state", "M2-A/update-762"), ("checkpoint_id", "epoch-035"),
])
def test_malformed_complete_rows_fail_validation(field, value):
    with pytest.raises(ValueError):
        normalize_observations([row(**{field: value})])


def test_incomplete_provenance_stays_null_and_dataclasses_are_revalidated():
    incomplete = {field.name: None for field in fields(MetricObservation)}
    incomplete.update(model="olmo", state="M2-A/update-762", arm="M2-A", metric="wikitext_bpb", direction="retention", role="gate", status="missing")
    result = compare(child=incomplete)
    assert result["child_value"] is result["gate_status"] is None
    assert normalize_observations([incomplete])[0]["source_path"] is None
    with pytest.raises(ValueError, match="null value"):
        normalize_observations([row(status="failed_pre_scoring")])
    direct = replace(MetricObservation.from_mapping(row()), value=float("nan"))
    with pytest.raises(ValueError, match="finite"):
        normalize_observations([direct])


def test_duplicate_and_wrong_endpoint_evidence_is_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        normalize_observations([row(), row()])
    wrong = row("M2-A", state="M2-A/update-381", checkpoint_id="update-381")
    assert compare(child=wrong)["comparison_status"] == "not_comparable"
    with pytest.raises(ValueError, match="frozen M2"):
        compare_wikitext_primary(row(), wrong, contract=replace(contract(), child_state=wrong["state"]))


STATES = {arm: f"{arm}/update-762" for arm in ("M2-A", "M2-B")}
SPECS = {
    "wikitext_bpb": {"role": "gate", "direction": "retention"},
    "hellaswag": {"role": "gate", "direction": "retention"},
    "winogender": {"role": "diagnostic", "direction": "retention"},
}


def build(rows, **changes):
    args = dict(model="olmo", metrics=iter(SPECS), endpoint_states=STATES, metric_specs=SPECS)
    args.update(changes)
    return build_both_arm_schema(rows, **args)


def test_generator_metrics_cover_both_arms_without_invented_roles():
    result = build([row("M2-A")])
    assert len(result) == 6
    for entry in result:
        assert entry["role"] == SPECS[entry["metric"]]["role"]
        if entry["status"] == "missing":
            assert entry["value"] is entry["denominator"] is entry["source_path"] is None
            assert set(entry) >= {field.name for field in fields(MetricObservation)}
            normalize_observations([entry])


@pytest.mark.parametrize("extra", [
    row("M2-A", state="M2-A/update-381", checkpoint_id="update-381"), row(),
    row("M2-B", model="qwen"), row("M2-B", metric="not_requested"),
])
def test_schema_never_silently_discards_extra_rows(extra):
    with pytest.raises(ValueError, match="outside"):
        build([row("M2-A"), extra])


@pytest.mark.parametrize("states", [{}, {"M2-A": STATES["M2-A"]}, {**STATES, "extra": "x"}, {**STATES, "M2-A": None}])
def test_malformed_endpoint_contract_rejected(states):
    with pytest.raises(ValueError, match="endpoint"):
        build([], endpoint_states=states)


def test_metric_registry_requires_explicit_unique_roles():
    with pytest.raises(ValueError, match="unique"):
        build([], metrics=["wikitext_bpb", "wikitext_bpb"])
    with pytest.raises(ValueError, match="metric_specs"):
        build([], metric_specs={})
    with pytest.raises(ValueError, match="disagrees"):
        build([row("M2-A", metric="hellaswag", role="diagnostic")])
