"""Reference SFT/DPO training entry point with PEFT and MLflow tracking."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import mlflow
import torch
import yaml
from datasets import Dataset, load_dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed
from trl import DPOConfig, DPOTrainer, SFTConfig, SFTTrainer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="SFT or DPO YAML config")
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate configuration without loading data or a model",
    )
    return parser.parse_args()


def load_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        config = yaml.safe_load(source)
    if not isinstance(config, dict):
        raise ValueError("training configuration must be a YAML mapping")

    required_sections = {"model", "dataset", "training", "mlflow"}
    missing = required_sections - config.keys()
    if missing:
        raise ValueError(f"missing configuration sections: {sorted(missing)}")
    if config.get("mode") not in {"sft", "dpo"}:
        raise ValueError("mode must be either 'sft' or 'dpo'")
    return config


def load_split(dataset_config: dict[str, Any], split: str) -> Dataset:
    files = dataset_config.get(f"{split}_files")
    if not files:
        raise ValueError(f"dataset.{split}_files must contain at least one URI")

    kwargs: dict[str, Any] = {
        "data_files": {split: files},
        "split": split,
    }
    if dataset_config.get("name"):
        kwargs["name"] = dataset_config["name"]
    if dataset_config.get("num_proc"):
        kwargs["num_proc"] = int(dataset_config["num_proc"])

    dataset = load_dataset(dataset_config["path"], **kwargs)
    if not isinstance(dataset, Dataset):
        raise TypeError(f"expected a Dataset for split {split!r}")
    return dataset


def normalize_dpo_columns(dataset: Dataset, dataset_config: dict[str, Any]) -> Dataset:
    rename = {
        dataset_config.get("prompt_field", "prompt"): "prompt",
        dataset_config.get("chosen_field", "chosen"): "chosen",
        dataset_config.get("rejected_field", "rejected"): "rejected",
    }
    for source, target in rename.items():
        if source not in dataset.column_names:
            raise ValueError(f"DPO dataset is missing required column {source!r}")
        if source != target:
            dataset = dataset.rename_column(source, target)
    return dataset


def create_peft_config(config: dict[str, Any]) -> LoraConfig | None:
    peft_config = config.get("peft", {})
    if not peft_config.get("enabled", False):
        return None
    return LoraConfig(
        r=int(peft_config["r"]),
        lora_alpha=int(peft_config["lora_alpha"]),
        lora_dropout=float(peft_config["lora_dropout"]),
        bias=str(peft_config.get("bias", "none")),
        task_type=str(peft_config.get("task_type", "CAUSAL_LM")),
        target_modules=list(peft_config["target_modules"]),
    )


def common_training_arguments(config: dict[str, Any]) -> dict[str, Any]:
    training = config["training"]
    return {
        "output_dir": training["output_dir"],
        "num_train_epochs": float(training["num_train_epochs"]),
        "per_device_train_batch_size": int(training["per_device_train_batch_size"]),
        "per_device_eval_batch_size": int(training["per_device_eval_batch_size"]),
        "gradient_accumulation_steps": int(training["gradient_accumulation_steps"]),
        "learning_rate": float(training["learning_rate"]),
        "warmup_ratio": float(training["warmup_ratio"]),
        "weight_decay": float(training["weight_decay"]),
        "logging_steps": int(training["logging_steps"]),
        "eval_strategy": "steps",
        "eval_steps": int(training["eval_steps"]),
        "save_strategy": "steps",
        "save_steps": int(training["save_steps"]),
        "save_total_limit": int(training["save_total_limit"]),
        "gradient_checkpointing": bool(training.get("gradient_checkpointing", True)),
        "bf16": bool(training.get("bf16", False)),
        "tf32": bool(training.get("tf32", False)),
        "seed": int(config.get("seed", 42)),
        "report_to": ["mlflow"],
        "run_name": config["mlflow"]["run_name"],
        "remove_unused_columns": False,
    }


def build_trainer(
    config: dict[str, Any],
    model: AutoModelForCausalLM,
    tokenizer: AutoTokenizer,
    train_dataset: Dataset,
    eval_dataset: Dataset,
) -> SFTTrainer | DPOTrainer:
    training = config["training"]
    peft_config = create_peft_config(config)
    common = common_training_arguments(config)

    if config["mode"] == "sft":
        text_field = config["dataset"].get("text_field", "text")
        if text_field not in train_dataset.column_names:
            raise ValueError(f"SFT dataset is missing text column {text_field!r}")
        arguments = SFTConfig(
            **common,
            max_length=int(training["max_seq_length"]),
            dataset_text_field=text_field,
            dataset_num_proc=int(config["dataset"].get("num_proc", 1)),
        )
        return SFTTrainer(
            model=model,
            args=arguments,
            train_dataset=train_dataset,
            eval_dataset=eval_dataset,
            processing_class=tokenizer,
            peft_config=peft_config,
        )

    train_dataset = normalize_dpo_columns(train_dataset, config["dataset"])
    eval_dataset = normalize_dpo_columns(eval_dataset, config["dataset"])
    arguments = DPOConfig(
        **common,
        max_length=int(training["max_length"]),
        beta=float(training["beta"]),
        loss_type=[str(training.get("loss_type", "sigmoid"))],
    )
    return DPOTrainer(
        model=model,
        args=arguments,
        train_dataset=train_dataset,
        eval_dataset=eval_dataset,
        processing_class=tokenizer,
        peft_config=peft_config,
    )


def main() -> None:
    args = parse_args()
    config = load_config(args.config)
    if args.validate_only:
        print(json.dumps({"config": str(args.config), "mode": config["mode"], "valid": True}))
        return

    set_seed(int(config.get("seed", 42)))
    model_config = config["model"]
    dtype_name = str(model_config.get("torch_dtype", "bfloat16"))
    torch_dtype = getattr(torch, dtype_name)

    tokenizer = AutoTokenizer.from_pretrained(
        model_config["name_or_path"],
        revision=model_config.get("revision"),
        trust_remote_code=bool(model_config.get("trust_remote_code", False)),
        use_fast=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        model_config["name_or_path"],
        revision=model_config.get("revision"),
        trust_remote_code=bool(model_config.get("trust_remote_code", False)),
        dtype=torch_dtype,
        use_cache=not bool(config["training"].get("gradient_checkpointing", True)),
    )
    train_dataset = load_split(config["dataset"], "train")
    eval_dataset = load_split(config["dataset"], "eval")
    trainer = build_trainer(config, model, tokenizer, train_dataset, eval_dataset)

    mlflow_config = config["mlflow"]
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", mlflow_config["tracking_uri"])
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(mlflow_config["experiment_name"])

    tags = {str(key): str(value) for key, value in mlflow_config.get("tags", {}).items()}
    with mlflow.start_run(run_name=mlflow_config["run_name"], tags=tags) as run:
        mlflow.log_dict(config, "configuration/training.yaml")
        mlflow.log_params(
            {
                "mode": config["mode"],
                "base_model": model_config["name_or_path"],
                "seed": config.get("seed", 42),
                "peft_enabled": config.get("peft", {}).get("enabled", False),
            }
        )
        result = trainer.train()
        trainer.log_metrics("train", result.metrics)
        trainer.save_metrics("train", result.metrics)

        evaluation_metrics = trainer.evaluate()
        trainer.log_metrics("eval", evaluation_metrics)
        trainer.save_metrics("eval", evaluation_metrics)

        output_dir = Path(config["training"]["output_dir"])
        trainer.save_model(output_dir)
        tokenizer.save_pretrained(output_dir)
        mlflow.log_artifacts(str(output_dir), artifact_path="model")
        run_id = run.info.run_id

    registered_model_name = mlflow_config.get("registered_model_name")
    model_version = None
    if registered_model_name:
        model_version = mlflow.register_model(
            model_uri=f"runs:/{run_id}/model",
            name=registered_model_name,
        ).version

    print(
        json.dumps(
            {
                "mlflow_run_id": run_id,
                "model_version": model_version,
                "registered_model_name": registered_model_name,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
