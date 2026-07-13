# Fine-tuning pipeline

`pipelines/argo/model-fine-tune.yaml` is the reference SFT/DPO path. It launches
`pipelines/training/train.py` with Accelerate, TRL, PEFT, MLflow, and versioned datasets from
S3-compatible object storage.

## Image contract

The workflow intentionally requires an `image` parameter. Supply an immutable, scanned, signed
accelerator image that contains this repository and the versions in
`pipelines/training/requirements.txt`. Install PyTorch from the CUDA or ROCm wheel index matching
the cluster driver; do not use the repository's CPU-only `trainer` image for a production run.

The checked-in Accelerate profile requests four GPUs on one node. Change
`config/training/accelerate.yaml` and the workflow GPU request together. The included
`deepspeed-zero3.json` is an optional profile: an image using it must also install a compatible
DeepSpeed release and change the Accelerate distributed type explicitly.

## Inputs and outputs

- SFT and DPO configs are in `config/training/`.
- Dataset URIs must resolve through the configured object-store credentials.
- The base model revision and datasets must be immutable before a release run.
- Metrics, parameters, lineage, and registered model versions are written to MLflow.
- Model output is also emitted as an Argo artifact through the configured artifact repository.

Submit after the image and datasets are available:

```sh
argo submit --namespace "$LLMOPS_NAMESPACE" \
  --from workflowtemplate/model-fine-tune \
  --parameter image=ghcr.io/example-org/llmops-trainer-gpu@sha256:REPLACE_ME \
  --parameter mode=sft
```

Run DPO only after resolving `config/training/dpo.yaml` to the immutable SFT artifact. Promotion
still requires the normal evaluation gate and compound release registration; an MLflow model
version alone is not deployable identity.
