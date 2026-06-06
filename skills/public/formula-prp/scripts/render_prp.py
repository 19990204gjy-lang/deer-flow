from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

DEFAULT_INPUT_PATH = Path("output") / "output2.json"
DEFAULT_OUTPUT_PATH = Path("output") / "prp.md"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def escape_markdown_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def normalize_trigger_points(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def render_prp(payload: dict[str, Any]) -> str:
    biz_model_name = str(payload.get("biz_model_name") or "单据")
    formulas = payload.get("formulas")
    if not isinstance(formulas, list):
        raise ValueError("output2.json must contain a formulas array.")

    lines = [
        "# PRP-FORMULA",
        "",
        "---",
        "",
        "### Goal",
        f"基于公式配置`formulas`，反向生成{biz_model_name}详情页公式/计算规则PRP。",
        "---",
        "",
        "### Detail",
        "",
        "|中文字段|字段路径|触发点|启用|计算逻辑|",
        "| --- | --- | --- | --- | --- |",
    ]

    for item in formulas:
        if not isinstance(item, dict):
            continue
        field_name = escape_markdown_cell(item.get("field_name"))
        field_path = escape_markdown_cell(item.get("field_path"))
        trigger_points = "、".join(normalize_trigger_points(item.get("trigger_points")))
        enabled = "true" if bool(item.get("enabled", True)) else "false"
        calc_logic = escape_markdown_cell(item.get("calc_logic"))
        lines.append(f"|{field_name}| {field_path} | {trigger_points} | {enabled} |{calc_logic}|")

    return "\n".join(lines) + "\n"


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render PRP Formula markdown from output2.json.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="Input output2.json path.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output markdown path.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = read_json(args.input)
    content = render_prp(payload)
    write_text(args.output, content)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
