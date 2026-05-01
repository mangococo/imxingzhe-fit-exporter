#!/usr/bin/env python3
"""
Export FIT files from imxingzhe workout records.

Usage:
  IMXINGZHE_TOKEN='your-token' python3 imxingzhe_export_fit.py

If the site requires cookies in addition to the Bearer token:
  IMXINGZHE_TOKEN='your-token' IMXINGZHE_COOKIE='cookie string' python3 imxingzhe_export_fit.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any


BASE_URL = "https://www.imxingzhe.com"
LIST_PATH = "/api/v1/pgworkout/"
FIT_PATH_TEMPLATE = "/api/v1/workout/{workout_id}/fit/"


class AuthExpired(RuntimeError):
    """Raised when imxingzhe asks the user to log in again."""


class AuthState:
    def __init__(self, token: str, cookie: str | None, open_browser: bool = True) -> None:
        self.token = token
        self.cookie = cookie
        self.open_browser = open_browser

    def headers(self) -> dict[str, str]:
        return build_headers(self.token, self.cookie)

    def refresh_interactively(self) -> None:
        print("\n认证信息已过期，需要通过浏览器重新获取。")
        print("请按以下步骤操作：")
        print(f"1. 在浏览器打开并登录：{BASE_URL}/workouts/list")
        print("2. 打开开发者工具 -> Network，刷新页面或点击运动记录列表接口。")
        print("3. 找到 /api/v1/pgworkout/ 请求，复制 Request Headers 里的 Authorization。")
        print("4. 如接口仍失败，再复制同一个请求里的 Cookie。")
        if self.open_browser:
            try:
                webbrowser.open(f"{BASE_URL}/workouts/list")
            except Exception:
                pass

        token_input = input(
            "\n粘贴新的 Authorization 或 Bearer token；直接回车表示沿用当前 token："
        ).strip()
        if token_input:
            if token_input.lower().startswith("authorization:"):
                token_input = token_input.split(":", 1)[1].strip()
            if token_input.lower().startswith("bearer "):
                token_input = token_input[7:].strip()
            self.token = token_input

        cookie_input = input(
            "粘贴新的 Cookie；直接回车表示沿用当前 cookie；输入 - 表示清空 cookie："
        ).strip()
        if cookie_input == "-":
            self.cookie = None
        elif cookie_input:
            if cookie_input.lower().startswith("cookie:"):
                cookie_input = cookie_input.split(":", 1)[1].strip()
            self.cookie = cookie_input

        print("已更新认证信息，继续当前任务。\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export all imxingzhe workout FIT files named by workout title."
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("IMXINGZHE_TOKEN"),
        help="Bearer token. Defaults to IMXINGZHE_TOKEN.",
    )
    parser.add_argument(
        "--cookie",
        default=os.environ.get("IMXINGZHE_COOKIE"),
        help="Optional Cookie header. Defaults to IMXINGZHE_COOKIE.",
    )
    parser.add_argument(
        "--output-dir",
        default="xingzhe_fit",
        help="Directory to save .fit files. Defaults to ./xingzhe_fit.",
    )
    parser.add_argument("--limit", type=int, default=16, help="Page size. Defaults to 16.")
    parser.add_argument("--offset", type=int, default=0, help="Initial offset. Defaults to 0.")
    parser.add_argument("--sport", default="", help="Optional sport filter.")
    parser.add_argument("--year", default="", help="Optional year filter.")
    parser.add_argument("--month", default="", help="Optional month filter.")
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.2,
        help="Seconds to sleep between downloads. Defaults to 0.2.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional safety limit for pages, useful for testing.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing files. By default existing files are skipped.",
    )
    parser.add_argument(
        "--no-open-browser",
        action="store_true",
        help="Do not try to open the browser when authentication expires.",
    )
    return parser.parse_args()


def build_headers(token: str, cookie: str | None = None) -> dict[str, str]:
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Authorization": f"Bearer {token}",
        "Referer": f"{BASE_URL}/workouts/list",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
        ),
    }
    if cookie:
        headers["Cookie"] = cookie
    return headers


def is_auth_error_payload(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False

    code = first_present(payload, ("code", "status", "status_code", "error_code"))
    if str(code) in {"401", "403"}:
        return True

    message = str(first_present(payload, ("message", "msg", "detail", "error")) or "").lower()
    auth_words = ("unauthorized", "forbidden", "login", "token", "认证", "登录")
    return any(word in message for word in auth_words)


def looks_like_login_html(body: bytes) -> bool:
    sample = body[:1000].decode("utf-8", errors="ignore").lower()
    return "<html" in sample and ("login" in sample or "登录" in sample)


def request_json_once(url: str, headers: dict[str, str], timeout: int = 30) -> Any:
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            body_bytes = response.read()
            final_url = response.geturl()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        if exc.code in {401, 403}:
            raise AuthExpired(f"HTTP {exc.code}: {detail[:500]}") from exc
        raise RuntimeError(f"HTTP {exc.code} while fetching {url}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error while fetching {url}: {exc}") from exc

    if "/login" in urllib.parse.urlparse(final_url).path or looks_like_login_html(body_bytes):
        raise AuthExpired(f"Redirected to login page while fetching {url}")

    body = body_bytes.decode(charset)
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Response is not JSON for {url}: {body[:500]}") from exc

    if is_auth_error_payload(payload):
        raise AuthExpired(f"API response indicates authentication expired: {body[:500]}")
    return payload


def request_json(url: str, auth: AuthState, timeout: int = 30) -> Any:
    while True:
        try:
            return request_json_once(url, auth.headers(), timeout=timeout)
        except AuthExpired as exc:
            print(f"\n认证失败：{exc}", file=sys.stderr)
            auth.refresh_interactively()


def request_bytes_once(url: str, headers: dict[str, str], timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            final_url = response.geturl()
            content_type = response.headers.get_content_type()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        if exc.code in {401, 403}:
            raise AuthExpired(f"HTTP {exc.code}: {detail[:500]}") from exc
        raise RuntimeError(f"HTTP {exc.code} while downloading {url}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error while downloading {url}: {exc}") from exc

    if "/login" in urllib.parse.urlparse(final_url).path or looks_like_login_html(body):
        raise AuthExpired(f"Redirected to login page while downloading {url}")
    if content_type == "application/json":
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            payload = None
        if is_auth_error_payload(payload):
            raise AuthExpired(f"API response indicates authentication expired: {body[:500]!r}")
    return body


def request_bytes(url: str, auth: AuthState, timeout: int = 60) -> bytes:
    while True:
        try:
            return request_bytes_once(url, auth.headers(), timeout=timeout)
        except AuthExpired as exc:
            print(f"\n认证失败：{exc}", file=sys.stderr)
            auth.refresh_interactively()


def first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value not in (None, ""):
            return value
    return None


def extract_records(payload: Any) -> tuple[list[dict[str, Any]], int | None, str | None]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)], None, None

    if not isinstance(payload, dict):
        raise RuntimeError(f"Unexpected list response type: {type(payload).__name__}")

    total = first_present(payload, ("count", "total", "total_count"))
    next_url = first_present(payload, ("next", "next_url"))

    candidate = first_present(payload, ("results", "data", "list", "items", "workouts"))
    if isinstance(candidate, dict):
        total = total or first_present(candidate, ("count", "total", "total_count"))
        next_url = next_url or first_present(candidate, ("next", "next_url"))
        candidate = first_present(candidate, ("results", "data", "list", "items", "workouts"))

    if not isinstance(candidate, list):
        raise RuntimeError(
            "Cannot find workout records in list response. "
            "Expected one of: results/data/list/items/workouts."
        )

    records = [item for item in candidate if isinstance(item, dict)]
    return records, int(total) if total is not None and str(total).isdigit() else None, next_url


def get_workout_id(record: dict[str, Any]) -> str:
    workout_id = first_present(record, ("id", "workout_id", "workoutId"))
    if workout_id is None:
        raise RuntimeError(f"Workout record has no id field: {record}")
    return str(workout_id)


def get_title(record: dict[str, Any], workout_id: str) -> str:
    title = first_present(record, ("title", "name", "workout_title", "workoutTitle"))
    if title is None:
        return f"workout_{workout_id}"
    title = str(title).strip()
    return title or f"workout_{workout_id}"


def safe_filename(title: str, workout_id: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", title).strip(" .")
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = f"workout_{workout_id}"
    if len(name) > 180:
        name = name[:180].rstrip(" .")
    return f"{name}.fit"


def unique_path(output_dir: Path, filename: str, workout_id: str) -> Path:
    path = output_dir / filename
    if not path.exists():
        return path

    stem = Path(filename).stem
    suffixed = output_dir / f"{stem}_{workout_id}.fit"
    return suffixed


def build_list_url(args: argparse.Namespace, offset: int) -> str:
    query = urllib.parse.urlencode(
        {
            "offset": offset,
            "limit": args.limit,
            "sport": args.sport,
            "year": args.year,
            "month": args.month,
        }
    )
    return f"{BASE_URL}{LIST_PATH}?{query}"


def download_fit(
    auth: AuthState,
    output_dir: Path,
    record: dict[str, Any],
    overwrite: bool,
) -> tuple[str, Path, bool]:
    workout_id = get_workout_id(record)
    title = get_title(record, workout_id)
    path = unique_path(output_dir, safe_filename(title, workout_id), workout_id)

    if path.exists() and not overwrite:
        return workout_id, path, False

    url = f"{BASE_URL}{FIT_PATH_TEMPLATE.format(workout_id=urllib.parse.quote(workout_id))}"
    content = request_bytes(url, auth)

    if not content:
        raise RuntimeError(f"Downloaded empty FIT file for workout {workout_id}")

    tmp_path = path.with_suffix(path.suffix + ".part")
    tmp_path.write_bytes(content)
    tmp_path.replace(path)
    return workout_id, path, True


def main() -> int:
    args = parse_args()
    if not args.token:
        print("Missing token. Set IMXINGZHE_TOKEN or pass --token.", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    auth = AuthState(args.token, args.cookie, open_browser=not args.no_open_browser)

    offset = args.offset
    page_index = 0
    total_seen = 0
    downloaded = 0
    skipped = 0
    failed = 0

    while True:
        if args.max_pages is not None and page_index >= args.max_pages:
            print(f"Reached --max-pages={args.max_pages}; stopping.")
            break

        list_url = build_list_url(args, offset)
        payload = request_json(list_url, auth)
        records, total, next_url = extract_records(payload)

        if not records:
            print(f"No more records at offset={offset}.")
            break

        print(f"Page {page_index + 1}: offset={offset}, records={len(records)}")

        for record in records:
            try:
                workout_id, path, did_download = download_fit(
                    auth=auth,
                    output_dir=output_dir,
                    record=record,
                    overwrite=args.overwrite,
                )
                if did_download:
                    downloaded += 1
                    print(f"  downloaded {workout_id} -> {path.name}")
                else:
                    skipped += 1
                    print(f"  skipped existing {workout_id} -> {path.name}")
                if args.sleep > 0:
                    time.sleep(args.sleep)
            except Exception as exc:  # noqa: BLE001 - keep exporting remaining records.
                failed += 1
                record_id = first_present(record, ("id", "workout_id", "workoutId")) or "unknown"
                print(f"  failed {record_id}: {exc}", file=sys.stderr)

        total_seen += len(records)
        page_index += 1

        if total is not None and total_seen >= total:
            break

        if next_url:
            parsed_next = urllib.parse.urlparse(str(next_url))
            query = urllib.parse.parse_qs(parsed_next.query)
            next_offsets = query.get("offset")
            if next_offsets and next_offsets[0].isdigit():
                offset = int(next_offsets[0])
            else:
                offset += args.limit
        else:
            if len(records) < args.limit:
                break
            offset += args.limit

    print(
        f"Done. output_dir={output_dir}, downloaded={downloaded}, "
        f"skipped={skipped}, failed={failed}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
