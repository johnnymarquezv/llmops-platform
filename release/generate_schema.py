"""Generate the checked-in compound release JSON Schema."""

import json
from pathlib import Path

from llmops_contracts.release import CompoundRelease


def main() -> None:
    target = Path(__file__).with_name("schema.json")
    target.write_text(
        json.dumps(CompoundRelease.model_json_schema(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
