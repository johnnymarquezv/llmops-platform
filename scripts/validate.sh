#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"

if ! command -v kubectl >/dev/null 2>&1; then
  printf 'kubectl is required for Kustomize rendering.\n' >&2
  exit 1
fi

overlays=(
  local-core
  local-full
  staging
  production
)

for overlay in "${overlays[@]}"; do
  path="$ROOT_DIR/deploy/k8s/overlays/$overlay"
  printf 'Rendering %s...\n' "$overlay"
  kubectl kustomize "$path" >/dev/null
done

for script in "$ROOT_DIR"/scripts/*.sh "$ROOT_DIR"/scripts/orbstack/*.sh; do
  bash -n "$script"
done

ROOT_DIR="$ROOT_DIR" python3 - <<'PY'
import ast
import json
import os
import re
from pathlib import Path

root = Path(os.environ["ROOT_DIR"])

for path in (root / "pipelines" / "training").glob("*.py"):
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

for path in (
    root / "config" / "observability" / "llmops-overview.json",
    root / "config" / "training" / "deepspeed-zero3.json",
):
    with path.open(encoding="utf-8") as source:
        json.load(source)

image_line = re.compile(r"^\s*image:\s*([^\s#]+)", re.MULTILINE)
unpinned = []
for base in (root / "deploy", root / "pipelines", root / "scripts"):
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix not in {".yaml", ".yml", ".sh"}:
            continue
        for image in image_line.findall(path.read_text(encoding="utf-8")):
            normalized_image = image.strip("'\"")
            if (
                path == root / "pipelines" / "argo" / "model-fine-tune.yaml"
                and normalized_image == "{{inputs.parameters.image}}"
            ):
                continue
            if "@sha256:" not in image and ":" not in image.rsplit("/", 1)[-1]:
                unpinned.append(f"{path.relative_to(root)}: {image}")
            if image.endswith(":latest"):
                unpinned.append(f"{path.relative_to(root)}: {image}")

if unpinned:
    raise SystemExit("unpinned container images:\n" + "\n".join(unpinned))
PY

if command -v kubeconform >/dev/null 2>&1; then
  for overlay in "${overlays[@]}"; do
    kubectl kustomize "$ROOT_DIR/deploy/k8s/overlays/$overlay" |
      kubeconform \
        -strict \
        -summary \
        -ignore-missing-schemas \
        -kubernetes-version 1.32.0
  done
else
  printf 'kubeconform not installed; schema validation skipped.\n'
fi

printf 'All Kustomize overlays and static checks passed.\n'
