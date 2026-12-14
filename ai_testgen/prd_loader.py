"""需求文档加载：Markdown / txt / docx / pdf -> Markdown 文本。"""

from __future__ import annotations

from pathlib import Path

from ai_testgen.state import ROOT, TestgenError


def resolve_input_path(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    for base in (Path.cwd(), ROOT):
        candidate = base / path
        if candidate.exists():
            return candidate.resolve()
    return (ROOT / path).resolve()


def _read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise TestgenError(f"无法解码文件（尝试过 UTF-8/GB18030）：{path}")


def _read_docx(path: Path) -> str:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出明确提示
        raise TestgenError("读取 .docx 需要安装 python-docx：pip install python-docx") from exc

    document = docx.Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for table_index, table in enumerate(document.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            rows.append("| " + " | ".join(cells) + " |")
        if rows:
            parts.append(f"\n表格 {table_index}：\n\n" + "\n".join(rows))
    return "\n\n".join(parts).strip()


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise TestgenError("读取 .pdf 需要安装 pypdf：pip install pypdf") from exc

    reader = PdfReader(str(path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"## PDF 第 {index} 页\n\n{text}")
    content = "\n\n".join(pages).strip()
    if not content:
        raise TestgenError(
            "PDF 未提取到文本，可能是扫描件；请先转成 Markdown/txt 后再上传"
        )
    return content


def load_prd(source: Path) -> str:
    suffix = source.suffix.lower()
    if not source.exists():
        raise TestgenError(f"需求文档不存在：{source}")
    if suffix in {".md", ".markdown", ".txt"}:
        text = _read_text(source)
    elif suffix == ".docx":
        text = _read_docx(source)
    elif suffix == ".pdf":
        text = _read_pdf(source)
    elif suffix == ".doc":
        raise TestgenError("不支持旧版 .doc，请另存为 .docx 或 .md 后再导入")
    else:
        raise TestgenError(
            f"不支持的需求文档格式：{suffix}（支持 .md / .txt / .docx / .pdf）"
        )
    text = text.strip()
    if not text:
        raise TestgenError(f"需求文档内容为空：{source}")
    return text + "\n"
