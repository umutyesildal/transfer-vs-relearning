# Transfer vs. Relearning in Cross-Lingual Factual Adaptation

This repository contains the code, controlled synthetic data, evaluation pipeline, and research record for the thesis **Transfer vs. Relearning in Cross-Lingual Factual Adaptation**.

The study asks whether language models can use facts taught in English when asked about them in Turkish, and what changes when those facts are presented again during Turkish adaptation. It follows 500 synthetic person–relation–object facts across three models: OLMo-2-0425-1B, Qwen2.5-1.5B, and SmolLM2-1.7B.

## Study design and endpoint results

M0 is the pretrained model; M1 follows controlled English factual teaching. From the same M1 checkpoint, two matched-budget Turkish adaptation arms run in parallel: M2-A uses general Turkish text, while M2-B adds Turkish factual re-exposure for selected facts. M2-B is a sibling of M2-A, not a continuation.

The table reports the thesis's matched mC4 endpoint bare-question panel. Each cell is the number of correct full answers out of 100 questions for that model, state, and question language. No candidate answers are supplied; a correct English or Turkish target counts.

| Model | Question language | M1 | M2-A (mC4) | M2-B (mC4 + selected facts) |
|---|---|---:|---:|---:|
| OLMo | Turkish | 14/100 | 9/100 | 12/100 |
| OLMo | English | 47/100 | 78/100 | 72/100 |
| Qwen | Turkish | 41/100 | 35/100 | 37/100 |
| Qwen | English | 65/100 | 64/100 | 57/100 |
| SmolLM | Turkish | 15/100 | 5/100 | 6/100 |
| SmolLM | English | 73/100 | 60/100 | 60/100 |

For Turkish questions, both adaptation arms are below M1 for every model. M2-B is slightly above M2-A in this panel, but remains below M1; the paired subject-cluster intervals include or touch zero. English factual-answer outcomes vary by model. These are descriptive results from synthetic facts, single-seed training, and AI-assisted review of saved answers.

Factual answering is measured separately from Turkish language capability. The thesis reports improved Turkish Wikipedia text prediction (BPB) and TurBLiMP grammatical discrimination after adaptation for all three models. Candidate-answer ranking is a recognition measure, not generated recall. Better text fit or candidate recognition does not by itself establish better unaided factual answering.

## Repository map

- [Training code](src/transfer_vs_relearning/training/clm.py)
- [Evaluator](src/transfer_vs_relearning/evaluation/evaluator.py) and [metric implementations](src/transfer_vs_relearning/metrics/core.py)
- [Evaluation task registry](configs/evaluation/eval_v2_registry.yaml)
- [Synthetic Relation V2 data guide](tools/synthetic-data/data/releases/relation_v2/v1/README.md) and [generator](tools/synthetic-data/generate_relation_v2_dataset.py)
- [Training test](tests/test_training_answer_only.py) and [evaluation test](tests/test_evaluation_core.py)

## Minimal local check

From the repository root, install the locked development dependencies and run a small CPU-only test slice:

```bash
uv sync --extra dev
uv run pytest tests/test_training_answer_only.py tests/test_evaluation_core.py
```

The test run does not require HU, a GPU, model weights, or corpus downloads. Dependency installation may need network access.

## Thesis and license

The older [working paper](paper/transfer_or_relearning_wip/) is retained as historical material and predates the M1/M2 results. The detailed current thesis draft and appendices are not included here; the results summarized above come from that work.

The source code is licensed under the [MIT License](LICENSE). Thesis text is separate from the code license.
