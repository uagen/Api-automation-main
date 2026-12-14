"""校验 OpenAPI 文档。

用法：
    python scripts/validate_spec.py config/openapi/api.yaml
    python scripts/validate_spec.py https://api.example.com/openapi.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx
import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[1]


def parse_spec(text: str, suffix: str = "") -> dict:
    suffix = suffix.lower()
    if suffix == ".json":
        return json.loads(text)
    if suffix in {".yaml", ".yml"}:
        return yaml.safe_load(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return yaml.safe_load(text)


def load_spec(source: str) -> dict:
    if source.startswith(("http://", "https://")):
        response = httpx.get(source, timeout=20, follow_redirects=True)
        response.raise_for_status()
        return parse_spec(response.text)

    path = Path(source)
    if not path.is_absolute():
        path = ROOT / path
    return parse_spec(path.read_text(encoding="utf-8"), path.suffix)


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 OpenAPI/Swagger 文档")
    parser.add_argument("source", help="OpenAPI 文件路径或 URL")
    args = parser.parse_args()

    try:
        spec = load_spec(args.source)
        validate(spec)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1

    paths = spec.get("paths", {})
    operation_count = sum(
        1
        for item in paths.values()
        for method in item
        if method.lower() in {"get", "post", "put", "patch", "delete", "head", "options"}
    )
    print(f"[PASS] 合法 OpenAPI 文档：{args.source}")
    print(f"       title={spec.get('info', {}).get('title')!r}")
    print(f"       version={spec.get('openapi') or spec.get('swagger')}")
    print(f"       paths={len(paths)}, operations={operation_count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
