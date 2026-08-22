#!/usr/bin/env python3
"""
Verify the deployed shayz.world against the Is Agentic audit criteria.

    python3 tests/verify_live.py                  # against production
    python3 tests/verify_live.py --base http://localhost:8000

Unlike test_site.py, which reads files, this hits real URLs and checks
status codes, headers, and served bodies. Run it after every deploy.
Exits non-zero if any REQUIRED check fails; header-negotiation checks are
reported as EXPECTED-FAIL on GitHub Pages, which cannot set headers.
"""

from __future__ import annotations

import argparse
import html as html_mod
import re
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "https://shayz.world"
UA = "shayz-verify/1.0 (+https://shayz.world)"

GREEN, RED, YELLOW, DIM, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"

results: list[tuple[str, str, str]] = []  # (state, label, detail)


def record(state: str, label: str, detail: str = "") -> None:
    results.append((state, label, detail))
    colour = {"PASS": GREEN, "FAIL": RED, "XFAIL": YELLOW}[state]
    print(f"  {colour}{state:<5}{RESET} {label}" + (f" {DIM}— {detail}{RESET}" if detail else ""))


def fetch(url: str, accept: str | None = None) -> tuple[int, dict[str, str], str]:
    """Return (status, lowercased headers, body). Never raises on 4xx/5xx."""
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    if accept:
        request.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8", "replace")
            headers = {k.lower(): v for k, v in response.headers.items()}
            return response.status, headers, body
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        headers = {k.lower(): v for k, v in error.headers.items()}
        return error.code, headers, body


def visible_text(markup: str) -> str:
    text = re.sub(r"<!--.*?-->", "", markup, flags=re.S)
    for tag in ("script", "style", "svg", "template"):
        text = re.sub(rf"<{tag}\b.*?</{tag}>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html_mod.unescape(text)).strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=DEFAULT_BASE)
    base = parser.parse_args().base.rstrip("/")

    print(f"\nVerifying {base}\n")

    # ── 1. content without JavaScript ────────────────────────────────
    print("1. Content without JavaScript")
    for path in ("/", "/about", "/contact", "/privacy"):
        status, _, body = fetch(base + path)
        if status != 200:
            record("FAIL", f"{path} reachable", f"HTTP {status}")
            continue
        chars = len(visible_text(body))
        h1s = re.findall(r"<h1\b[^>]*>(.*?)</h1>", body, re.S | re.I)
        ok = chars >= 500 and len(h1s) == 1
        record(
            "PASS" if ok else "FAIL",
            f"{path} — {chars} chars, {len(h1s)} H1",
            "" if ok else "needs >=500 chars and exactly one H1",
        )
        if h1s:
            heading = visible_text(h1s[0])
            record(
                "PASS" if len(heading) > 10 else "FAIL",
                f"{path} H1 is descriptive",
                f'"{heading[:70]}"',
            )

    # ── 2. agent-friendly 404 ────────────────────────────────────────
    print("\n2. Agent-friendly 404")
    status, _, body = fetch(base + "/some-path-that-does-not-exist")
    record(
        "PASS" if status == 404 else "FAIL",
        "nonexistent path returns 404",
        f"HTTP {status}",
    )
    for needle, label in (
        ("/llms.txt", "404 body points at llms.txt"),
        ("/sitemap.xml", "404 body points at sitemap.xml"),
        ("# 404", "404 body carries a markdown heading"),
        ("/about", "404 body offers site-map links"),
    ):
        record("PASS" if needle in body else "FAIL", label)
    status_md, _, _ = fetch(base + "/404.md")
    record("PASS" if status_md == 200 else "FAIL", "/404.md served", f"HTTP {status_md}")

    # ── 3. markdown content negotiation ──────────────────────────────
    print("\n3. Markdown content negotiation (acceptmarkdown.com)")
    status, headers, _ = fetch(base + "/", accept="text/markdown")
    content_type = headers.get("content-type", "")
    vary = headers.get("vary", "")
    negotiated = "markdown" in content_type
    varies = "accept" in vary.lower().replace("accept-encoding", "")
    record(
        "PASS" if negotiated else "XFAIL",
        "Accept: text/markdown returns text/markdown",
        f"got {content_type or 'no content-type'}",
    )
    record(
        "PASS" if varies else "XFAIL",
        "Vary includes Accept",
        f'got "{vary}"',
    )
    if not (negotiated and varies):
        print(
            f"    {DIM}GitHub Pages cannot set headers or negotiate. edge/negotiate.mjs\n"
            f"    implements both and is tested; deploying it needs a proxy.{RESET}"
        )
    # What IS achievable statically: discoverable markdown twins.
    for path, twin in (
        ("/", "/index.md"), ("/about", "/about.md"),
        ("/contact", "/contact.md"), ("/privacy", "/privacy.md"),
    ):
        status_twin, _, body_twin = fetch(base + twin)
        ok = status_twin == 200 and body_twin.lstrip().startswith("# ")
        record("PASS" if ok else "FAIL", f"{twin} served as markdown", f"HTTP {status_twin}")
        _, _, page = fetch(base + path)
        declared = re.search(
            r'<link[^>]+rel="alternate"[^>]+type="text/markdown"[^>]+href="([^"]+)"', page
        ) or re.search(
            r'<link[^>]+rel="alternate"[^>]+href="([^"]+)"[^>]+type="text/markdown"', page
        )
        record(
            "PASS" if declared and declared.group(1) == twin else "FAIL",
            f"{path} declares rel=alternate -> {twin}",
        )

    # ── 4. brand discoverability (on-site signals only) ──────────────
    print("\n4. Brand discoverability (on-site signals)")
    _, _, home = fetch(base + "/")
    for pattern, label in (
        (r'rel="canonical"\s+href="https://shayz\.world/"', "canonical is the apex"),
        (r'"@type":\s*"Person"', "Person entity in JSON-LD"),
        (r'"alternateName"', "alternateName lists the handles"),
        (r'google-site-verification', "Search Console verification present"),
    ):
        record("PASS" if re.search(pattern, home) else "FAIL", label)
    status_robots, _, robots = fetch(base + "/robots.txt")
    record(
        "PASS" if status_robots == 200 and "Sitemap:" in robots else "FAIL",
        "robots.txt advertises the sitemap",
    )
    print(f"    {DIM}Ranking for \"shayz\" is off-site work — see the change summary.{RESET}")

    # ── 5. agent instructions ────────────────────────────────────────
    print("\n5. Agent instruction / when-to-use")
    status, headers, llms = fetch(base + "/llms.txt")
    record("PASS" if status == 200 else "FAIL", "/llms.txt served", f"HTTP {status}")
    if status == 200:
        for pattern, label in (
            (r"\A#\s+\S", "opens with an H1"),
            (r"(?m)^>\s+\S", "has a blockquote summary"),
            (r"(?im)^##\s+When to use", "has a 'when to use' section"),
            (r"(?im)^##\s+Pages", "has a Pages file list"),
            (r"(?i)do \*\*not\*\* use", "states negative scope"),
        ):
            record("PASS" if re.search(pattern, llms) else "FAIL", label)
        # llms.txt links are absolute production URLs; when verifying a
        # local build, re-point them at the base under test.
        dead = []
        for url in re.findall(r"\((https://shayz\.world/[^)]+)\)", llms):
            probe = url if base.startswith("https://shayz.world") else (
                base + url.removeprefix("https://shayz.world")
            )
            if fetch(probe)[0] != 200:
                dead.append(url)
        record("PASS" if not dead else "FAIL", "every llms.txt link resolves", ", ".join(dead))

    # ── 6. trust anchor pages ────────────────────────────────────────
    print("\n6. Trust anchor pages")
    for path in ("/about", "/contact", "/privacy"):
        status, _, body = fetch(base + path)
        chars = len(visible_text(re.search(
            r"<main\b[^>]*>(.*?)</main>", body, re.S | re.I
        ).group(1))) if status == 200 and "<main" in body else 0
        ok = status == 200 and chars >= 500
        record(
            "PASS" if ok else "FAIL",
            f"{path} has >=500 chars of prose",
            f"HTTP {status}, {chars} chars",
        )

    # ── supporting files ─────────────────────────────────────────────
    print("\nSupporting files")
    for path in ("/sitemap.xml", "/style.css", "/favicon.ico",
                 "/icons/favicon.svg", "/icons/site.webmanifest", "/icons/og.png"):
        status, _, _ = fetch(base + path)
        record("PASS" if status == 200 else "FAIL", path, f"HTTP {status}")

    # ── summary ──────────────────────────────────────────────────────
    passed = sum(1 for state, _, _ in results if state == "PASS")
    failed = [r for r in results if r[0] == "FAIL"]
    xfailed = sum(1 for state, _, _ in results if state == "XFAIL")

    print(f"\n{'─' * 62}")
    print(f"  {GREEN}{passed} passed{RESET}", end="")
    if xfailed:
        print(f"   {YELLOW}{xfailed} expected-fail (host limitation){RESET}", end="")
    if failed:
        print(f"   {RED}{len(failed)} failed{RESET}")
        for _, label, detail in failed:
            print(f"    {RED}✗{RESET} {label} {DIM}{detail}{RESET}")
    else:
        print()
    print(f"{'─' * 62}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
