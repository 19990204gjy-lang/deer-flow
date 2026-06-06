from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

"""
脚本设计逻辑：
1. 调固定的 PRD API 拿到 JSON（token 由外部透传）
2. 解析 prd_spec_attr_func_cfg[*].field_attr_cfg_cont
3. 保留 def_v 中包含 + - * / × ÷ = 的字段
4. 排除类似序号的字段
5. 额外提取“发生变化 / 重新计算”提示，供后续大模型判断使用
6. 仅输出初版 JSON 到 output/output.json
"""

DEFAULT_INPUT_PATH: Path | None = None
DEFAULT_OUTPUT_DIR = Path("output")
DEFAULT_INITIAL_JSON_PATH = DEFAULT_OUTPUT_DIR / "output.json"
DEFAULT_PRD_API_URL = "https://dmp-itrc-at-test.apps.digiwincloud.com.cn/restful/standard/dmp-itrc/esp/executeEspRequest"
DEFAULT_PRD_TOKEN = None
DEFAULT_PRD_FILE_NO = "SZDOC0001"

FORMULA_OPERATOR_PATTERN = re.compile(r"[+\-*/×÷=]")
FALSE_VALUES = {"", "0", "false", "none", "null", "no", "n", "否"}
EMPTY_TEXT_VALUES = {"", "无", "none", "null"}
RECALC_KEYWORDS = ("发生变化", "重新计算")


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text()


def extract_first_json_object(text: str) -> str:
    start = text.find("{")
    if start < 0:
        raise ValueError("Input text does not contain a JSON object.")

    depth = 0
    in_string = False
    escape = False
    for idx in range(start, len(text)):
        char = text[idx]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]

    raise ValueError("Input text contains an unfinished JSON object.")


def load_json_from_text(text: str) -> dict[str, Any]:
    stripped = text.strip()
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        data = json.loads(extract_first_json_object(stripped))

    if not isinstance(data, dict):
        raise ValueError("Parsed PRD result must be a JSON object.")
    return data


def fetch_prd_result(
    api_url: str,
    token: str,
    prd_file_no: str,
    timeout: float,
    retries: int,
    retry_delay: float,
) -> dict[str, Any]:
    payload = {
        "data": {
            "serviceName": "dmp_itrc.prd_spec.get",
            "params": {
                "prd_spec": [
                    {
                        "prd_file_no": prd_file_no,
                    }
                ]
            },
        }
    }
    headers = {
        "Content-Type": "application/json",
        "token": token,
    }

    encoded_payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            api_url,
            data=encoded_payload,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
            return load_json_from_text(raw)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            last_error = RuntimeError(f"PRD API HTTP {exc.code}: {body}")
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc

        if attempt < retries:
            time.sleep(retry_delay * attempt)

    raise RuntimeError(f"Failed to fetch PRD spec after {retries} attempts: {last_error}")


def parse_json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip():
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def is_non_empty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() not in EMPTY_TEXT_VALUES
    if isinstance(value, (list, tuple, set)):
        return any(is_non_empty(item) for item in value)
    if isinstance(value, dict):
        return any(is_non_empty(item) for item in value.values())
    return bool(value)


def is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() not in FALSE_VALUES
    return bool(value)


def formula_enabled(tab_cfg_cont: dict[str, Any]) -> bool:
    dis = tab_cfg_cont.get("cnst", {}).get("dis", {})
    return not (isinstance(dis, dict) and is_truthy(dis.get("on")))


def build_field_path(field: dict[str, Any]) -> str:
    reg_obj_path = str(field.get("reg_obj_path") or "").strip().strip("/")
    normalized_path = reg_obj_path.replace("/", ".")
    field_no = str(field.get("field_no") or "").strip()
    if normalized_path and field_no:
        return f"{normalized_path}.{field_no}"
    return field_no or normalized_path


def has_formula_operator(value: Any) -> bool:
    return bool(FORMULA_OPERATOR_PATTERN.search(str(value or "")))


def extract_recalc_notes(source_def_v: Any) -> list[str]:
    text = str(source_def_v or "")
    notes: list[str] = []
    for note in re.findall(r"（([^）]*(?:发生变化|重新计算)[^）]*)）", text):
        cleaned = note.strip()
        if cleaned:
            notes.append(f"（{cleaned}）")
    for note in re.findall(r"\(([^)]*(?:发生变化|重新计算)[^)]*)\)", text):
        cleaned = note.strip()
        if cleaned:
            notes.append(f"（{cleaned}）")
    return list(dict.fromkeys(notes))


def has_recalc_hint(source_def_v: Any) -> bool:
    text = str(source_def_v or "")
    return any(keyword in text for keyword in RECALC_KEYWORDS)


def is_sequence_like_candidate(candidate: dict[str, Any]) -> bool:
    field_name = str(candidate.get("field_name") or "")
    field_no = str(candidate.get("field_no") or "").lower()
    text = str(candidate.get("source_def_v") or "")
    combined = f"{field_name}\n{field_no}\n{text}"
    name_matches = any(keyword in field_name for keyword in ("序号", "流水号", "行号"))
    field_matches = field_no in {"seq", "line_no", "row_no"} or field_no.endswith("_seq")
    text_matches = any(keyword in combined for keyword in ("从1开始", "自动+1", "自动加1", "逐行自动"))
    return (name_matches or field_matches) and text_matches


def get_prd_specs(prd_result: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[Any] = [
        prd_result.get("response", {}).get("data", {}).get("prd_spec"),
        prd_result.get("data", {}).get("prd_spec"),
        prd_result.get("prd_spec"),
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    return []


def collect_formula_candidates(prd_result: dict[str, Any]) -> tuple[str, list[dict[str, Any]], int, int, int, int]:
    biz_model_name = ""
    field_count = 0
    def_v_field_count = 0
    operator_candidate_count = 0
    sequence_like_excluded_count = 0
    candidates: list[dict[str, Any]] = []

    for spec in get_prd_specs(prd_result):
        biz_model_name = biz_model_name or str(spec.get("biz_model_name") or "")
        attr_cfg_list = spec.get("prd_spec_attr_func_cfg", [])
        if not isinstance(attr_cfg_list, list):
            continue

        for raw_field in attr_cfg_list:
            if not isinstance(raw_field, dict):
                continue

            field_count += 1
            tab_cfg_cont = parse_json_object(raw_field.get("field_attr_cfg_cont"))
            def_v = tab_cfg_cont.get("def_v")
            if not is_non_empty(def_v):
                continue

            def_v_field_count += 1
            source_def_v = str(def_v).strip()
            if not has_formula_operator(source_def_v):
                continue

            operator_candidate_count += 1
            candidate = {
                "seq": raw_field.get("seq"),
                "field_name": raw_field.get("field_name") or tab_cfg_cont.get("title") or "",
                "field_no": raw_field.get("field_no") or "",
                "field_path": build_field_path(raw_field),
                "tab_name": raw_field.get("tab_name") or "",
                "reg_obj_zh_name": raw_field.get("reg_obj_zh_name") or "",
                "enabled": formula_enabled(tab_cfg_cont),
                "source_def_v": source_def_v,
                "has_recalc_hint": has_recalc_hint(source_def_v),
                "recalc_notes": extract_recalc_notes(source_def_v),
            }
            if is_sequence_like_candidate(candidate):
                sequence_like_excluded_count += 1
                continue
            candidates.append(candidate)

    candidates.sort(key=lambda item: (item.get("seq") is None, item.get("seq") or 0))
    return (
        biz_model_name,
        candidates,
        field_count,
        def_v_field_count,
        operator_candidate_count,
        sequence_like_excluded_count,
    )


def build_initial_payload(
    source: str,
    prd_file_no: str,
    biz_model_name: str,
    candidates: list[dict[str, Any]],
    field_count: int,
    def_v_field_count: int,
    operator_candidate_count: int,
    sequence_like_excluded_count: int,
) -> dict[str, Any]:
    return {
        "source": source,
        "prd_file_no": prd_file_no,
        "biz_model_name": biz_model_name,
        "screening_summary": {
            "field_count": field_count,
            "def_v_field_count": def_v_field_count,
            "arithmetic_operator_filtered_field_count": operator_candidate_count,
            "sequence_like_excluded_field_count": sequence_like_excluded_count,
            "formula_candidate_count": len(candidates),
        },
        "formula_candidates": candidates,
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch PRD result and output the initial formula candidate JSON."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="Optional local PRD query result txt/json path. If omitted, fetch the PRD API first.")
    parser.add_argument(
        "--initial-json",
        type=Path,
        default=DEFAULT_INITIAL_JSON_PATH,
        help="Output initial JSON path.",
    )
    parser.add_argument("--prd-api-url", default=DEFAULT_PRD_API_URL, help="DMP ITRC PRD query API URL.")
    parser.add_argument("--prd-token", default=DEFAULT_PRD_TOKEN, help="DMP ITRC token header value.")
    parser.add_argument("--prd-file-no", default=DEFAULT_PRD_FILE_NO, help="PRD file number, e.g. SZDOC0001.")
    parser.add_argument("--request-timeout", type=float, default=30.0, help="PRD API request timeout in seconds.")
    parser.add_argument("--request-retries", type=int, default=3, help="PRD API retry attempts.")
    parser.add_argument("--request-retry-delay", type=float, default=1.5, help="Base PRD API retry delay in seconds.")
    parser.add_argument("--dry-run", action="store_true", help="Print counts without writing files.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])

    if args.input:
        prd_result = load_json_from_text(read_text(args.input))
        source = str(args.input)
    else:
        if not args.prd_token:
            print("--prd-token is required when --input is omitted.", file=sys.stderr)
            return 2
        prd_result = fetch_prd_result(
            api_url=args.prd_api_url,
            token=args.prd_token,
            prd_file_no=args.prd_file_no,
            timeout=args.request_timeout,
            retries=args.request_retries,
            retry_delay=args.request_retry_delay,
        )
        source = f"{args.prd_api_url} prd_file_no={args.prd_file_no}"

    (
        biz_model_name,
        candidates,
        field_count,
        def_v_field_count,
        operator_candidate_count,
        sequence_like_excluded_count,
    ) = collect_formula_candidates(prd_result)
    initial_payload = build_initial_payload(
        source=source,
        prd_file_no=args.prd_file_no,
        biz_model_name=biz_model_name,
        candidates=candidates,
        field_count=field_count,
        def_v_field_count=def_v_field_count,
        operator_candidate_count=operator_candidate_count,
        sequence_like_excluded_count=sequence_like_excluded_count,
    )

    if args.dry_run:
        print(json.dumps(initial_payload["screening_summary"], ensure_ascii=False, indent=2))
        return 0

    write_json(args.initial_json, initial_payload)
    print(
        "Screening summary: "
        f"def_v fields={def_v_field_count}, "
        f"arithmetic operator candidates={operator_candidate_count}, "
        f"sequence-like excluded={sequence_like_excluded_count}, "
        f"formula candidates={len(candidates)}",
        file=sys.stderr,
    )
    print(f"Wrote {args.initial_json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
