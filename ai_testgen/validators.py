"""生成用例的静态校验：编译、收集、密钥扫描、断言强度。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from ai_testgen.state import PATHS, ROOT

SECRET_PATTERNS = [
    (
        "error",
        re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
        "疑似模型/API Key 明文",
    ),
    (
        "error",
        re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}"),
        "疑似 Bearer token 明文",
    ),
    (
        "warning",
        re.compile(
            r"(?i)['\"](password|passwd|secret|api[_-]?key|access[_-]?token)['\"]\s*:\s*['\"][^'\"]{3,}['\"]"
        ),
        "字面量中包含敏感字段值，请确认是否为测试数据",
    ),
]


def scan_secrets(directory: Path) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    for path in sorted(directory.glob("*.py")):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line_number, line in enumerate(lines, start=1):
            for severity, pattern, message in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(
                        (severity, f"{path.name}:{line_number} {message}")
                    )
    return findings


def check_assertion_strength(directory: Path) -> list[str]:
    warnings: list[str] = []
    for path in sorted(directory.glob("test_*.py")):
        content = path.read_text(encoding="utf-8", errors="replace")
        blocks = re.split(r"\n(?=def test_)", content)
        for block in blocks:
            match = re.search(r"def (test_[A-Za-z0-9_]+)\(", block)
            if not match:
                continue
            function_name = match.group(1)
            assert_count = len(re.findall(r"^\s*assert\s+", block, flags=re.MULTILINE))
            if assert_count <= 1:
                warnings.append(
                    f"{path.name}::{function_name} 只有状态码断言，需补充业务断言或标记 needs_human_review"
                )
    return warnings


def compile_check(directory: Path) -> tuple[bool, str]:
    result = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", str(directory)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout or "") + (result.stderr or "")
    return result.returncode == 0, output.strip()


def collect_check(directory: Path) -> tuple[bool, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            str(directory),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    return result.returncode == 0, output


def _truncate(text: str, limit: int = 4000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... (已截断，共 {len(text)} 字符)"


def validate_generated(
    run_dir: Path,
    points_doc: dict,
    catalog: dict,
) -> dict:
    generated_dir = run_dir / PATHS["generated_dir"]
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    files = sorted(generated_dir.glob("test_*.py")) if generated_dir.exists() else []
    add(
        "生成文件存在",
        bool(files),
        f"found {len(files)} file(s)"
        if files
        else f"{PATHS['generated_dir'].as_posix()} 下没有 test_*.py",
    )

    if files:
        compile_ok, compile_output = compile_check(generated_dir)
        add("compileall", compile_ok, compile_output or "OK")

        collect_ok, collect_output = collect_check(generated_dir)
        add("pytest --collect-only", collect_ok, _truncate(collect_output))

        findings = scan_secrets(generated_dir)
        errors = [message for severity, message in findings if severity == "error"]
        warnings = [message for severity, message in findings if severity == "warning"]
        add(
            "敏感信息扫描",
            not errors,
            "\n".join(errors + warnings) or "未发现明文密钥",
        )

        assertion_warnings = check_assertion_strength(generated_dir)
        add(
            "断言强度检查",
            True,
            "\n".join(assertion_warnings) or "所有生成用例均已包含额外断言",
        )

    catalog_map = {op["operation_id"]: op for op in catalog.get("operations", [])}
    destructive_errors = []
    for index, point in enumerate(points_doc.get("test_points", [])):
        operation = catalog_map.get(point.get("operation_id"))
        if operation and operation["destructive"] and point.get("destructive") is not True:
            destructive_errors.append(
                f"test_points[{index}] {point.get('requirement_id')}: "
                "写操作未标记 destructive"
            )
    add(
        "写操作保护",
        not destructive_errors,
        "\n".join(destructive_errors) or "所有写操作均已标记 destructive",
    )

    passed = all(check["passed"] for check in checks)
    result = {"passed": passed, "checks": checks}
    report_path = run_dir / PATHS["validation"]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 生成用例校验报告",
        "",
        f"- 结果：{'PASS' if passed else 'FAIL'}",
        f"- 检查项：{len(checks)}",
        "",
        "## 检查结果",
        "",
    ]
    for check in checks:
        status = "PASS" if check["passed"] else "FAIL"
        lines.append(f"### [{status}] {check['name']}")
        lines.append("")
        if check.get("detail"):
            lines.append("```text")
            lines.append(check["detail"])
            lines.append("```")
        lines.append("")
    report_path.write_text("\n".join(lines), encoding="utf-8")
    result["report_path"] = report_path
    return result
