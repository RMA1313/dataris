"""Export and check the maintained frontend OpenAPI contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "frontend-handoff" / "openapi.json"
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "apps" / "api")]


def document() -> dict[str, Any]:
    from dataris_api.config import ApplicationSettings
    from dataris_api.main import create_app

    return create_app(ApplicationSettings.from_environment()).openapi()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def check_compatibility(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for path, methods in old.get("paths", {}).items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            replacement = new.get("paths", {}).get(path, {}).get(method)
            if replacement is None:
                errors.append(f"removed operation {method.upper()} {path}")
                continue
            current_responses = replacement.get("responses", {})
            for status, response in operation.get("responses", {}).items():
                if status not in current_responses:
                    errors.append(f"removed response {status} from {method.upper()} {path}")
                for media, content in response.get("content", {}).items():
                    schema = content.get("schema")
                    actual = (
                        current_responses.get(status, {})
                        .get("content", {})
                        .get(media, {})
                        .get("schema")
                    )
                    if schema and actual and schema != actual:
                        errors.append(f"changed response schema {status} {method.upper()} {path}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("export", "check"))
    args = parser.parse_args()
    generated = document()
    if args.command == "export":
        OUTPUT.write_bytes(canonical(generated))
        return 0
    try:
        existing = json.loads(OUTPUT.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Cannot read maintained OpenAPI export: {error}", file=sys.stderr)
        return 1
    errors = check_compatibility(existing, generated)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if canonical(existing) != canonical(generated):
        print("OpenAPI export is stale; run python scripts/api_contract.py export", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
