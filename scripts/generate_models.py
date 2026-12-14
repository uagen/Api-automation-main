"""从 OpenAPI 生成 Pydantic v2 模型。

用法：
    python scripts/generate_models.py config/openapi/api.yaml api/schemas/generated.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="OpenAPI -> Pydantic v2")
    parser.add_argument("input", help="OpenAPI YAML/JSON 文件")
    parser.add_argument(
        "output",
        nargs="?",
        default="api/schemas/generated.py",
        help="输出文件（默认 api/schemas/generated.py）",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = ROOT / input_path
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = ROOT / output_path

    if not input_path.exists():
        print(f"[FAIL] 输入文件不存在：{input_path}")
        return 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "datamodel_code_generator",
        "--input",
        str(input_path),
        "--input-file-type",
        "openapi",
        "--output",
        str(output_path),
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--openapi-scopes",
        "schemas",
        "paths",
    ]
    print("[RUN]", " ".join(command))
    result = subprocess.run(command)
    if result.returncode != 0:
        print("[FAIL] 模型生成失败")
        return result.returncode

    print(f"[PASS] 已生成：{output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
