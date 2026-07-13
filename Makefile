SHELL := /bin/bash
.DEFAULT_GOAL := help

UV ?= uv
KUBECTL ?= kubectl
NAMESPACE ?= llmops
IMAGE_TAG ?= 0.1.0

.PHONY: help sync sync-pipeline sync-training sync-ragas sync-garak format lint \
	typecheck test check schema kustomize-check images images-eval bootstrap \
	images-training deploy-core deploy-full seed smoke clean

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "; print "Targets:"} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-20s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

sync: ## Install all runtime and development packages
	$(UV) sync --all-packages

sync-pipeline: ## Install data and MLflow pipeline tools
	$(UV) sync --all-packages --group pipeline

sync-training: ## Install the optional fine-tuning toolchain
	$(UV) sync --all-packages --group training

sync-ragas: ## Install the isolated Ragas quality toolchain
	$(UV) sync --package llmops-evaluator --extra ragas

sync-garak: ## Install the isolated Garak security toolchain
	$(UV) sync --package llmops-evaluator --extra garak

format: ## Format Python source
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

lint: ## Run static lint checks
	$(UV) run ruff check .
	$(UV) run ruff format --check .

typecheck: ## Run strict Python type checking
	$(UV) run mypy packages/*/src services/*/src services/mcp/*/src

test: ## Run the test suite with coverage
	$(UV) run --all-packages pytest --cov --cov-report=term-missing --cov-report=xml

check: lint typecheck test schema kustomize-check ## Run all local quality gates

schema: ## Regenerate the release JSON Schema
	$(UV) run --package llmops-contracts python release/generate_schema.py

kustomize-check: ## Render all deployment overlays
	./scripts/validate.sh

images: ## Build local service images into OrbStack
	@for target in control-plane assistant evaluator mock-provider mcp-knowledge mcp-tickets mlflow; do \
		docker build --target "$$target" -t "llmops-$$target:$(IMAGE_TAG)" .; \
	done

images-eval: ## Build isolated Ragas and Garak images
	@for target in evaluator-ragas evaluator-garak; do \
		docker build --target "$$target" -t "llmops-$$target:$(IMAGE_TAG)" .; \
	done

images-training: ## Build the reference fine-tuning image
	docker build --target trainer -t "llmops-trainer:$(IMAGE_TAG)" .

bootstrap: ## Prepare the OrbStack Kubernetes cluster
	./scripts/bootstrap-orbstack.sh

deploy-core: ## Deploy the core local profile
	./scripts/deploy.sh local-core

deploy-full: ## Deploy the full local profile
	./scripts/deploy.sh local-full

seed: ## Seed local prompts, keys, corpus, and evaluation fixtures
	./scripts/seed.sh

smoke: ## Run the local end-to-end smoke test
	./scripts/smoke-test.sh

clean: ## Remove generated local artifacts
	rm -rf .artifacts reports coverage.xml .coverage
