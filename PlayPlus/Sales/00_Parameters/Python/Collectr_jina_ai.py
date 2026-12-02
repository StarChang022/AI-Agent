#!/usr/bin/env python3
"""Fetch URLs listed in Input.md via Jina AI Reader and save Markdown to Output_markdown.md."""

from __future__ import annotations

import argparse
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

JINA_READER_PREFIX = "https://r.jina.ai/"
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_DELAY_SECONDS = 1.0
MAX_RETRIES = 2
ANSI_YELLOW = "\033[33m"
ANSI_RESET = "\033[0m"

SALES_DIR = Path(__file__).resolve().parents[2]
DEFAULT_INPUT_PATH = SALES_DIR / "00_Storage" / "Input.md"
DEFAULT_OUTPUT_PATH = SALES_DIR / "00_Storage" / "Output_markdown.md"

MARKDOWN_LINK_RE = re.compile(r"^\[[^\]]*\]\((https?://[^)\s]+)\)$")


def build_ssl_context() -> ssl.SSLContext:
    """Create an SSL context, using certifi CA bundle if available."""
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def parse_url_line(raw_line: str) -> str | None:
    """Extract and normalize a URL from a single line of Input.md."""
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None

    # Strip common Markdown list prefixes (e.g. "- url" or "* url")
    if line.startswith(("- ", "* ")):
        line = line[2:].strip()

    # Support Markdown link syntax: [label](https://example.com)
    match = MARKDOWN_LINK_RE.match(line)
    if match:
        line = match.group(1)

    # Strip angle brackets if written as <https://example.com>
    if line.startswith("<") and line.endswith(">"):
        line = line[1:-1].strip()

    if not line:
        return None

    if not line.startswith(("http://", "https://")):
        line = f"https://{line}"

    return line


def load_urls(input_path: Path) -> list[str]:
    """Read and parse all target URLs from Input.md in order."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    urls: list[str] = []
    for line in input_path.read_text(encoding="utf-8").splitlines():
        url = parse_url_line(line)
        if url:
            urls.append(url)
    return urls


def fetch_markdown_via_jina(
    target_url: str,
    ssl_context: ssl.SSLContext,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    retries: int = MAX_RETRIES,
) -> str:
    """Fetch Markdown conversion for target_url from https://r.jina.ai/{target_url}."""
    jina_url = f"{JINA_READER_PREFIX}{target_url}"
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; CollectrJinaAI/1.0)",
        "Accept": "text/markdown, text/plain;q=0.9, */*;q=0.8",
    }
    api_key = os.environ.get("JINA_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(jina_url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl_context) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.read().decode(charset, errors="replace").strip()
        except urllib.error.HTTPError as exc:
            last_error = exc
            # Retry only on rate limit or transient server errors
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise

    assert last_error is not None
    raise last_error


def format_entry(index: int, target_url: str, body: str) -> str:
    """Format a single fetched entry as a Markdown section."""
    jina_url = f"{JINA_READER_PREFIX}{target_url}"
    return (
        f"## {index}. {target_url}\n\n"
        f"- Source: {jina_url}\n\n"
        f"{body}\n\n"
        f"---\n\n"
    )


def run(
    input_path: Path,
    output_path: Path,
    append: bool = False,
    delay: float = DEFAULT_DELAY_SECONDS,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> int:
    """Clear output_path first (unless appending), then convert URLs sequentially."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not append:
        output_path.write_text("", encoding="utf-8")
        print(f"Cleared output file: {output_path}")

    urls = load_urls(input_path)
    if not urls:
        print(f"No URLs found in {input_path}")
        return 0

    ssl_context = build_ssl_context()
    failed_count = 0

    with output_path.open("a", encoding="utf-8") as out_file:
        for index, url in enumerate(urls, start=1):
            print(f"[{index}/{len(urls)}] Fetching: {JINA_READER_PREFIX}{url}")
            try:
                markdown_content = fetch_markdown_via_jina(
                    url, ssl_context=ssl_context, timeout=timeout
                )
            except Exception as exc:  # noqa: BLE001
                failed_count += 1
                print(f"  -> Error: {exc}", file=sys.stderr)
                markdown_content = f"> Fetch failed: `{exc}`"

            out_file.write(format_entry(index, url, markdown_content))
            out_file.flush()

            if index < len(urls) and delay > 0:
                time.sleep(delay)

    print(
        f"Done. Processed {len(urls)} URL(s) "
        f"({len(urls) - failed_count} succeeded, {failed_count} failed) -> {output_path}"
    )
    print(f"{ANSI_YELLOW}【完成格式轉換】{ANSI_RESET}")
    return 1 if failed_count == len(urls) else 0


def parse_args() -> argparse.Namespace:
    """Parse optional CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Convert URLs from Input.md to Markdown via Jina AI and write to Output_markdown.md."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_PATH,
        help=f"Input file containing URLs (default: {DEFAULT_INPUT_PATH})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output Markdown file (default: {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="Append to Output_markdown.md instead of overwriting it.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY_SECONDS,
        help=f"Seconds to wait between requests (default: {DEFAULT_DELAY_SECONDS})",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP request timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS})",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    sys.exit(
        run(
            input_path=args.input,
            output_path=args.output,
            append=args.append,
            delay=args.delay,
            timeout=args.timeout,
        )
    )
