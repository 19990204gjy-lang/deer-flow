from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_INPUT_PATH = Path("output") / "prp.md"
DEFAULT_DMC_UPLOAD_URL = "https://dmc-test.digiwincloud.com.cn/api/dmc/v2/file/Athena/upload"
DEFAULT_STORAGE_PARAMS = {"encrypt": True}


def build_multipart_body(file_path: Path, file_info: str, boundary: str) -> bytes:
    mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    file_bytes = file_path.read_bytes()
    chunks: list[bytes] = []

    def add_text_part(name: str, value: str) -> None:
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"),
                value.encode("utf-8"),
                b"\r\n",
            ]
        )

    add_text_part("fileInfo", file_info)
    chunks.extend(
        [
            f"--{boundary}\r\n".encode("utf-8"),
            (
                f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'
            ).encode("utf-8"),
            f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
            file_bytes,
            b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
    )
    return b"".join(chunks)


def parse_storage_params(raw: str) -> dict[str, object]:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("--storage-params must be a JSON object.")
    return data


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Upload PRP markdown to DMC.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="PRP markdown file path.")
    parser.add_argument("--upload-url", default=DEFAULT_DMC_UPLOAD_URL, help="DMC upload endpoint.")
    parser.add_argument(
        "--storage-params",
        default=json.dumps(DEFAULT_STORAGE_PARAMS, ensure_ascii=False),
        help='JSON string for storage params, e.g. {"encrypt":true}.',
    )
    parser.add_argument("--auth-user", required=True, help="Value for digi-middleware-auth-user header.")
    parser.add_argument("--auth-app", required=True, help="Value for digi-middleware-auth-app header.")
    parser.add_argument("--file-info", default="", help="Value for multipart field fileInfo.")
    parser.add_argument("--timeout", type=float, default=60.0, help="HTTP request timeout in seconds.")
    parser.add_argument("--response-output", type=Path, help="Optional file path to save raw response text.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.input.is_file():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 2

    try:
        storage_params = parse_storage_params(args.storage_params)
    except (json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    query = urllib.parse.urlencode(
        {"storageParams": json.dumps(storage_params, ensure_ascii=False, separators=(",", ":"))}
    )
    upload_url = f"{args.upload_url}?{query}"

    boundary = f"----FormulaPrpBoundary{uuid.uuid4().hex}"
    body = build_multipart_body(args.input, args.file_info, boundary)
    headers = {
        "digi-middleware-auth-user": args.auth_user,
        "digi-middleware-auth-app": args.auth_app,
        "digi-middleware-storage-params": json.dumps(storage_params, ensure_ascii=False, separators=(",", ":")),
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    request = urllib.request.Request(upload_url, data=body, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        error_text = exc.read().decode("utf-8", errors="replace")
        print(f"DMC upload failed with HTTP {exc.code}: {error_text}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"DMC upload request failed: {exc}", file=sys.stderr)
        return 1

    if args.response_output:
        args.response_output.parent.mkdir(parents=True, exist_ok=True)
        args.response_output.write_text(response_text, encoding="utf-8")

    print(response_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
