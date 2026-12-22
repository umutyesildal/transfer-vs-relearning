from pathlib import Path
from types import SimpleNamespace

import pytest

from transfer_vs_relearning.pipeline.mc4_training_preparation import (
    ROLES,
    UPDATES,
    make_config,
    validate_config,
)
from transfer_vs_relearning.training.clm import (
    create_checkpoint_update_callback,
    resolve_checkpoint_updates,
)


def config(tmp_path: Path, role: str = "olmo") -> dict:
    return make_config(
        role,
        root=str(tmp_path / "training"),
        parent_manifest=str(tmp_path / "parents" / f"{role}.json"),
        block_root=str(tmp_path / "blocks"),
    )


@pytest.mark.parametrize("role", ROLES)
def test_exact_budget_and_irregular_early_saves(tmp_path, role):
    value = config(tmp_path, role)
    validate_config(value)
    training = value["training"]
    assert (
        training["max_steps"]
        * training["block_size"]
        * training["per_device_train_batch_size"]
        * training["gradient_accumulation_steps"]
        == 49_938_432
    )
    assert resolve_checkpoint_updates(training, 762) == UPDATES
    assert training["in_training_eval_updates"] == [8, 15, 38, 76, 152, 381, 762]
    assert value["metadata"]["synthetic_reexposure"] is False


@pytest.mark.parametrize(
    "key,value",
    [
        ("learning_rate", 2e-5),
        ("warmup_steps", 16),
        ("max_steps", 761),
        ("gradient_accumulation_steps", 16),
        ("checkpoint_updates", [762]),
        ("fp16", True),
    ],
)
def test_recipe_drift_fails_closed(tmp_path, key, value):
    config_value = config(tmp_path)
    config_value["training"][key] = value
    with pytest.raises(ValueError, match="drift"):
        validate_config(config_value)


def test_callbacks_only_on_frozen_updates():
    callback = create_checkpoint_update_callback(
        object, checkpoint_updates=UPDATES, evaluation_updates=UPDATES
    )
    for step in range(1, 763):
        control = SimpleNamespace(should_save=False, should_evaluate=False)
        callback.on_step_end(None, SimpleNamespace(global_step=step), control)
        assert control.should_save == (step in UPDATES)
        assert control.should_evaluate == (step in UPDATES)
