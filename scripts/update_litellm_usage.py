#!/usr/bin/env python3
"""Generate a public aggregate LiteLLM usage card from daily activity metadata."""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PAGE_SIZE = 1000
START_DATE = os.environ.get("LITELLM_START_DATE", "2025-06-30")
QUERY_END_DATE = datetime.now(timezone.utc).date().isoformat()
METRIC_KEYS = (
    "total_prompt_tokens",
    "total_completion_tokens",
    "total_tokens",
    "total_api_requests",
    "total_response_time_ms",
    "total_timed_requests",
    "total_successful_requests",
)


def fetch_page(base_url: str, api_key: str, page: int) -> dict:
    query = urllib.parse.urlencode(
        {
            "start_date": START_DATE,
            "end_date": QUERY_END_DATE,
            "page": page,
            "page_size": PAGE_SIZE,
        }
    )
    url = f"{base_url.rstrip('/')}/user/daily/activity?{query}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "github-profile-litellm-usage/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        # Never print the response body: it may contain account or proxy details.
        raise RuntimeError(f"LiteLLM API returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"LiteLLM API request failed: {type(exc).__name__}") from None

    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        raise RuntimeError("LiteLLM API returned invalid JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("metadata"), dict):
        raise RuntimeError("LiteLLM API response is missing metadata")
    return data


def number(value: object) -> int:
    if value is None:
        return 0
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        raise RuntimeError("LiteLLM API returned a non-numeric aggregate") from None


def compact(value: int) -> str:
    return f"{value:,}"


def svg_card(totals: dict[str, int], actual_start_date: str, actual_end_date: str) -> str:
    tokens = totals["total_tokens"]
    prompt = totals["total_prompt_tokens"]
    completion = totals["total_completion_tokens"]
    requests = totals["total_api_requests"]
    response_ms = totals["total_response_time_ms"]
    timed = totals["total_timed_requests"]
    successful = totals.get("total_successful_requests")

    if successful is None:
        coverage_cn = "计时覆盖率：暂无数据"
        coverage_en = "Timed request coverage: unavailable"
    else:
        coverage_cn = f"计时覆盖：{compact(timed)} / {compact(successful)} 个成功请求"
        coverage_en = f"Timed: {compact(timed)} / {compact(successful)} successful requests"

    duration = f"{response_ms / 3_600_000:,.2f} h"
    metrics = [
        ("总 Token 数", "TOTAL TOKENS", compact(tokens)),
        ("输入 Token 数", "INPUT TOKENS", compact(prompt)),
        ("输出 Token 数", "OUTPUT TOKENS", compact(completion)),
        ("API 请求数", "API REQUESTS", compact(requests)),
        ("成功请求耗时", "SUCCESSFUL REQUEST TIME", duration),
    ]
    # The final label is longer; reserve extra room on the right edge.
    positions = [36, 216, 396, 576, 720]
    blocks = []
    for (label_cn, label_en, value), x in zip(metrics, positions):
        blocks.append(
            f'<g transform="translate({x},0)">'
            f'<text class="label-cn" x="0" y="76">{html.escape(label_cn)}</text>'
            f'<text class="label" x="0" y="96">{html.escape(label_en)}</text>'
            f'<text class="value" x="0" y="132">{html.escape(value)}</text>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="190" viewBox="0 0 900 190" role="img" aria-labelledby="title desc">
<title id="title">LiteLLM global usage</title>
<desc id="desc">Aggregate LiteLLM usage from {actual_start_date} through {actual_end_date}.</desc>
<style>
  .bg {{ fill: #0d1117; }}
  .panel {{ fill: #161b22; stroke: #30363d; }}
  .heading-cn {{ fill: #8b949e; font: 500 12px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  .heading {{ fill: #f0f6fc; font: 600 18px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  .label-cn {{ fill: #c9d1d9; font: 500 11px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  .label {{ fill: #8b949e; font: 600 10px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; letter-spacing: .5px; }}
  .value {{ fill: #f0f6fc; font: 600 18px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  .foot-cn {{ fill: #c9d1d9; font: 10px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  .foot {{ fill: #8b949e; font: 10px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif; }}
  @media (prefers-color-scheme: light) {{
    .bg {{ fill: #ffffff; }} .panel {{ fill: #f6f8fa; stroke: #d0d7de; }}
    .heading,.value {{ fill: #1f2328; }} .heading-cn,.label-cn,.foot-cn,.label,.foot {{ fill: #59636e; }}
  }}
</style>
<rect class="bg" x="0" y="0" width="900" height="190" rx="12"/>
<rect class="panel" x="1" y="1" width="898" height="188" rx="11"/>
<text class="heading" x="36" y="46">Global Usage</text>
{''.join(blocks)}
<text class="foot-cn" x="36" y="158">{html.escape(coverage_cn)} · 耗时仅统计成功的非内部请求 · 统计范围：{actual_start_date} — {actual_end_date} UTC</text>
<text class="foot" x="36" y="176">{html.escape(coverage_en)} · Successful non-internal request time only · Range: {actual_start_date} — {actual_end_date} UTC</text>
</svg>
"""


def main() -> None:
    base_url = os.environ.get("LITELLM_BASE_URL", "").strip()
    api_key = os.environ.get("LITELLM_MASTER_KEY", "").strip()
    if not base_url or not api_key:
        raise RuntimeError("LITELLM_BASE_URL and LITELLM_MASTER_KEY are required")

    totals = {key: 0 for key in METRIC_KEYS}
    page = 1
    total_pages = None
    successful_count_available = True
    active_dates: set[str] = set()
    max_pages = 1000

    while True:
        if page > max_pages:
            raise RuntimeError("Pagination exceeded the safety limit")
        response = fetch_page(base_url, api_key, page)
        metadata = response["metadata"]

        # Track the first and last UTC dates that contain at least one request.
        daily_results = response.get("results")
        if not isinstance(daily_results, list):
            raise RuntimeError("LiteLLM API response is missing daily results")
        for item in daily_results:
            if not isinstance(item, dict):
                continue
            metrics = item.get("metrics")
            if not isinstance(metrics, dict) or number(metrics.get("api_requests", 0)) <= 0:
                continue
            request_date = item.get("date")
            if not isinstance(request_date, str):
                raise RuntimeError("LiteLLM API returned a request date in an invalid format")
            try:
                datetime.strptime(request_date, "%Y-%m-%d")
            except ValueError:
                raise RuntimeError("LiteLLM API returned a request date in an invalid format") from None
            active_dates.add(request_date)

        if total_pages is None:
            total_pages = number(metadata.get("total_pages", 1))
            if total_pages < 1:
                total_pages = 1
            if total_pages > max_pages:
                raise RuntimeError("API reported an unexpectedly large page count")
        elif number(metadata.get("total_pages", total_pages)) != total_pages:
            raise RuntimeError("Pagination metadata changed during the query")

        if "total_successful_requests" not in metadata:
            successful_count_available = False
        for key in METRIC_KEYS:
            if key in metadata:
                totals[key] += number(metadata[key])
            elif key in ("total_prompt_tokens", "total_completion_tokens",
                         "total_tokens", "total_api_requests", "total_response_time_ms",
                         "total_timed_requests"):
                raise RuntimeError(f"LiteLLM metadata is missing {key}")

        print(f"Fetched daily-activity page {page}/{total_pages}")
        if page >= total_pages or metadata.get("has_more") is False:
            break
        page += 1

    if not active_dates:
        raise RuntimeError("No request logs were found from the configured start date")
    actual_start_date = min(active_dates)
    actual_end_date = max(active_dates)

    # A missing successful-request count is displayed as unavailable, not fabricated.
    if not successful_count_available:
        totals.pop("total_successful_requests", None)

    output = Path("dist/litellm-usage.svg")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(svg_card(totals, actual_start_date, actual_end_date), encoding="utf-8")
    print(f"Generated {output}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
