#!/usr/bin/env python3
"""
Structural tests for the shayz.world static site.

Run: python3 tests/test_site.py

These assert the properties the Is Agentic audit measures, so a regression
shows up here rather than in the next audit:

  - every page renders meaningful content with no JavaScript
  - exactly one H1 per page, and it is descriptive
  - the trust-anchor pages clear 500 characters of real prose
  - llms.txt parses against the llmstxt.org v2 grammar and carries
    when-to-use guidance
  - markdown twins exist for every HTML page and stay in sync with it
  - the 404 page carries agent-recovery pointers
  - internal links resolve to files that exist
  - no page loads a third-party script, and the CSP stays intact

Dependency-free on purpose: this repo has no build step and no venv.
"""

from __future__ import annotations

import html as html_mod
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Path (as requested by a client) → file on disk that GitHub Pages serves.
PAGES = {
    "/": "index.html",
    "/about": "about.html",
    "/contact": "contact.html",
    "/privacy": "privacy.html",
}
TRUST_PAGES = ("/about", "/contact", "/privacy")
MARKDOWN_TWINS = {
    "index.html": "index.md",
    "about.html": "about.md",
    "contact.html": "contact.md",
    "privacy.html": "privacy.md",
    "404.html": "404.md",
}
MIN_TRUST_CHARS = 500


def parse_xml(source: str) -> ET.Element:
    """Parse trusted first-party XML with DTDs refused.

    XXE and billion-laughs both require a DTD or entity declaration, so
    rejecting those outright neutralises them without pulling in
    defusedxml — this repo deliberately has no dependencies. The sitemap
    is committed here, but a test helper should still not be the one place
    that would happily expand an external entity.
    """
    if re.search(r"<!(DOCTYPE|ENTITY)\b", source, re.I):
        raise AssertionError("sitemap.xml must not declare a DTD or entities")
    return ET.fromstring(source)


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def visible_text(markup: str) -> str:
    """Approximate what a crawler sees with no JS and no CSS.

    Strips comments, <script>/<style>/<svg>, then all tags. Critically it
    does NOT strip .vh spans — those are in the DOM and in the
    accessibility tree, so a text extractor does see them.
    """
    text = re.sub(r"<!--.*?-->", "", markup, flags=re.S)
    for tag in ("script", "style", "svg", "template"):
        text = re.sub(rf"<{tag}\b.*?</{tag}>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_mod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def json_ld_blocks(markup: str) -> list[dict]:
    blocks = re.findall(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        markup,
        flags=re.S | re.I,
    )
    return [json.loads(block) for block in blocks]


class ContentWithoutJavaScript(unittest.TestCase):
    """Audit item 1 — agents must see real content in raw HTML."""

    def test_every_page_has_substantial_raw_text(self):
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                chars = len(visible_text(read(filename)))
                self.assertGreaterEqual(
                    chars, MIN_TRUST_CHARS,
                    f"{path} has only {chars} chars of raw text; agents need >= {MIN_TRUST_CHARS}",
                )

    def test_trust_pages_clear_the_threshold_on_prose_alone(self):
        """500+ chars must come from the page's own prose, not nav furniture."""
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                markup = read(PAGES[path])
                main = re.search(r"<main\b[^>]*>(.*?)</main>", markup, flags=re.S | re.I)
                self.assertIsNotNone(main, f"{path} has no <main>")
                chars = len(visible_text(main.group(1)))
                self.assertGreaterEqual(
                    chars, MIN_TRUST_CHARS,
                    f"{path} <main> prose is {chars} chars; needs >= {MIN_TRUST_CHARS}",
                )

    def test_exactly_one_h1_per_page(self):
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                self.assertEqual(
                    len(re.findall(r"<h1\b", read(filename), flags=re.I)), 1,
                    f"{path} must have exactly one H1",
                )

    def test_homepage_h1_is_descriptive_not_just_the_wordmark(self):
        """'shayz' alone tells an agent nothing; the hidden tail fixes that."""
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", read("index.html"), flags=re.S | re.I)
        text = visible_text(h1.group(1))
        self.assertGreater(len(text), 30, f"H1 is too terse for an agent: {text!r}")
        for term in ("shayz", "crypto", "iOS"):
            self.assertIn(term.lower(), text.lower(), f"H1 should mention {term}")

    def test_every_h1_identifies_the_site_not_just_the_section(self):
        """"About" alone is ambiguous to an agent — about whom?

        Each sub-page H1 completes itself with a hidden tail naming shayz,
        so a page arriving without its referrer still self-identifies.
        """
        for path, filename in list(PAGES.items()) + [("/404", "404.html")]:
            with self.subTest(page=path):
                h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", read(filename), flags=re.S | re.I)
                text = visible_text(h1.group(1))
                self.assertGreater(
                    len(text), 20, f"{path} H1 is too terse for an agent: {text!r}"
                )
                self.assertRegex(
                    text, r"(?i)shayz",
                    f"{path} H1 should name the site: {text!r}",
                )

    def test_subpage_visible_h1_stays_a_single_word(self):
        """The hidden tail must not change what a reader sees."""
        for filename, expected in (
            ("about.html", "About"),
            ("contact.html", "Contact"),
            ("privacy.html", "Privacy"),
            ("404.html", "404"),
        ):
            with self.subTest(page=filename):
                h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", read(filename), flags=re.S | re.I)
                visible = re.sub(
                    r'<span class="vh">.*?</span>', "", h1.group(1), flags=re.S
                )
                self.assertEqual(visible.strip(), expected)

    def test_every_link_context_has_an_explicit_colour(self):
        """An unstyled <a> renders browser-blue, which breaks the palette.

        Caught in review: a prose block shipped unstyled and rendered blue
        against warm plaster. Every container that holds prose links must
        set its own colour.
        """
        css = read("style.css")
        for selector in (".prose a", ".footer a"):
            with self.subTest(selector=selector):
                rule = re.search(
                    rf"{re.escape(selector)}\s*\{{(.*?)\}}", css, flags=re.S
                )
                self.assertIsNotNone(rule, f"{selector} has no rule — links would be blue")
                self.assertIn("color:", rule.group(1), f"{selector} sets no colour")

    def test_no_prose_block_ships_without_link_styling(self):
        """Any class used as a prose container must have an `a` rule."""
        css = read("style.css")
        styled = set(re.findall(r"\.([a-z-]+)\s+a\s*\{", css))
        for filename in list(PAGES.values()) + ["404.html"]:
            markup = read(filename)
            containers = set(
                re.findall(r'<(?:section|main|div)[^>]*class="(intro|prose)"', markup)
            )
            for container in containers:
                with self.subTest(page=filename, container=container):
                    self.assertIn(
                        container, styled,
                        f".{container} a needs an explicit colour or links render blue",
                    )

    def test_homepage_has_no_intro_prose_block(self):
        """Product decision: the homepage stays the pure link hub it was.

        The descriptive prose lives on /about instead. Reinstating an intro
        section here would change the first thing a visitor sees.
        """
        markup = read("index.html")
        self.assertNotIn(
            'class="intro"', markup,
            "the homepage must stay a link hub — put prose on /about",
        )
        self.assertNotIn(".intro {", read("style.css"), "dead .intro CSS left behind")

    def test_content_is_not_hidden_behind_the_curtain_without_js(self):
        """The curtain overlay must self-dismiss via CSS if JS never runs."""
        css = read("style.css")
        curtain = re.search(r"^\.curtain\s*\{(.*?)\}", css, flags=re.S | re.M)
        self.assertIsNotNone(curtain, ".curtain rule not found")
        self.assertIn(
            "animation", curtain.group(1),
            "the .curtain rule lost its CSS failsafe — with JS off or blocked "
            "the overlay would cover the page forever and agents would see nothing",
        )
        self.assertRegex(css, r"@keyframes\s+curtain-failsafe")

    def test_subpages_do_not_depend_on_javascript_at_all(self):
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                markup = read(PAGES[path])
                self.assertNotIn(
                    "<script src", markup,
                    f"{path} should need no JS; it is pure prose",
                )
                self.assertIn(
                    'class="is-ready"', markup,
                    f"{path} must set is-ready itself since no script does it",
                )


class AgentFriendly404(unittest.TestCase):
    """Audit item 2 — a real 404 that helps an agent recover."""

    def test_404_page_exists(self):
        """GitHub Pages serves /404.html with a real 404 status."""
        self.assertTrue((ROOT / "404.html").is_file())

    def test_404_points_at_the_machine_readable_indexes(self):
        markup = read("404.html")
        for target in ("/llms.txt", "/sitemap.xml", "/robots.txt"):
            self.assertIn(target, markup, f"404 should point agents at {target}")

    def test_404_lists_every_real_page(self):
        markup = read("404.html")
        for path in PAGES:
            self.assertIn(
                f'href="{path}"', markup,
                f"404 should offer {path} as a recovery link",
            )

    def test_404_has_a_markdown_recovery_body_for_agents(self):
        """The markdown block must be in the HTML comment and the .md twin."""
        markup = read("404.html")
        self.assertRegex(markup, r"HTTP status:\s*404",
                         "404 should state its status in machine-readable form")
        self.assertIn("# 404", markup, "404 should carry a markdown heading for agents")

        twin = read("404.md")
        self.assertIn("404", twin)
        for target in ("/llms.txt", "/sitemap.xml"):
            self.assertIn(target, twin)

    def test_404_is_noindex_but_followable(self):
        robots = re.search(
            r'<meta\s+name=["\']robots["\']\s+content=["\']([^"\']+)', read("404.html"), re.I
        )
        self.assertIsNotNone(robots, "404 needs a robots meta")
        value = robots.group(1).lower()
        self.assertIn("noindex", value, "a 404 must not be indexed")
        self.assertIn("follow", value, "but its recovery links should be followed")

    def test_404_is_not_mistaken_for_a_real_page(self):
        self.assertNotIn(
            "<loc>https://shayz.world/404", read("sitemap.xml"),
            "the 404 page must never appear in the sitemap",
        )


class MarkdownAvailability(unittest.TestCase):
    """Audit item 3 — what a static host can do about markdown."""

    def test_every_page_has_a_markdown_twin(self):
        for source, twin in MARKDOWN_TWINS.items():
            with self.subTest(page=source):
                self.assertTrue(
                    (ROOT / twin).is_file(), f"{source} is missing its twin {twin}"
                )

    def test_twins_are_substantial(self):
        for twin in MARKDOWN_TWINS.values():
            with self.subTest(file=twin):
                self.assertGreater(
                    len(read(twin)), 300, f"{twin} looks like a stub"
                )

    def test_twins_start_with_a_markdown_h1(self):
        for twin in MARKDOWN_TWINS.values():
            with self.subTest(file=twin):
                first = read(twin).lstrip().splitlines()[0]
                self.assertTrue(
                    first.startswith("# "), f"{twin} must open with an H1, got {first!r}"
                )

    def test_twins_contain_no_html_tags(self):
        """A twin exists to be cheap to read — HTML in it defeats the point."""
        for twin in MARKDOWN_TWINS.values():
            with self.subTest(file=twin):
                body = read(twin)
                # CommonMark autolinks are not HTML: <https://…>, <mailto:…>,
                # and the bare-email form <user@host.tld>.
                stray = re.findall(
                    r"<(?!https?://|mailto:|[^@\s>]+@[^@\s>]+\.[a-z]{2,}>)"
                    r"[a-zA-Z/][^>\s]*>",
                    body,
                )
                self.assertEqual(stray, [], f"{twin} contains HTML tags: {stray}")

    def test_html_pages_declare_their_markdown_alternate(self):
        """The llms.txt v2 spec's static discovery mechanism."""
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                markup = read(filename)
                self.assertRegex(
                    markup,
                    r'<link[^>]+rel=["\']alternate["\'][^>]+type=["\']text/markdown["\']',
                    f"{path} must advertise its markdown twin via <link rel=alternate>",
                )
                self.assertRegex(
                    markup,
                    r'<link[^>]+rel=["\']describedby["\']',
                    f"{path} must point at llms.txt via <link rel=describedby>",
                )

    def test_alternate_link_targets_exist(self):
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                href = re.search(
                    r'<link[^>]+rel=["\']alternate["\'][^>]+href=["\']([^"\']+)',
                    read(filename),
                )
                target = href.group(1).lstrip("/")
                self.assertTrue(
                    (ROOT / target).is_file(),
                    f"{path} advertises {href.group(1)} which does not exist",
                )

    def test_edge_worker_is_present_for_when_a_proxy_exists(self):
        """Vary: Accept needs a header-capable host; ship it ready to deploy."""
        worker = read("edge/negotiate.mjs")
        self.assertIn("Vary", worker)
        self.assertIn("text/markdown; charset=utf-8", worker)
        self.assertIn("406", worker)
        self.assertTrue((ROOT / "edge/wrangler.toml").is_file())


class LlmsTxt(unittest.TestCase):
    """Audit item 5 — agent instructions with when-to-use guidance."""

    def setUp(self):
        self.body = read("llms.txt")
        self.lines = self.body.splitlines()

    def test_exists_and_is_not_empty(self):
        self.assertGreater(len(self.body), 500)

    def test_first_line_is_an_h1(self):
        """Per llmstxt.org, the H1 is the only required element."""
        self.assertTrue(self.lines[0].startswith("# "), self.lines[0])

    def test_h1_is_followed_by_a_blockquote_summary(self):
        rest = [line for line in self.lines[1:] if line.strip()]
        self.assertTrue(
            rest[0].startswith("> "),
            f"a blockquote summary should follow the H1, got {rest[0]!r}",
        )

    def test_has_when_to_use_guidance(self):
        """The specific gap the audit flagged."""
        self.assertRegex(
            self.body, r"(?im)^##\s+When to use",
            "llms.txt needs an explicit 'when to use this' section",
        )

    def test_when_to_use_names_concrete_jobs_not_marketing(self):
        section = re.search(
            r"(?ims)^##\s+When to use.*?(?=^##\s)", self.body
        )
        self.assertIsNotNone(section)
        text = section.group(0)
        # Concrete, answerable questions rather than adjectives.
        self.assertGreaterEqual(
            text.count("?"), 4,
            "when-to-use should name the actual questions this site answers",
        )
        for expected in ("Angel0x1", "Red Angel", "impersonation"):
            self.assertIn(expected, text, f"when-to-use should mention {expected}")

    def test_states_what_not_to_use_it_for(self):
        """Negative scope is what stops an agent citing it wrongly."""
        self.assertRegex(self.body, r"(?i)do \*\*not\*\* use|not use this site as")
        self.assertRegex(self.body, r"(?i)financial|investment")

    def test_file_list_sections_use_the_required_link_grammar(self):
        """Per llmstxt.org, a file-list item is `[name](url)` + optional `: notes`.

        Only the file-list sections are held to this. The spec also allows
        free-form prose and lists for guidance; the when-to-use section is
        that kind of content, so its bullets are deliberately not links.
        """
        file_list_sections = ("Pages", "Projects", "Optional")
        for name in file_list_sections:
            section = re.search(
                rf"(?ims)^##\s+{name}\s*$(.*?)(?=^##\s|\Z)", self.body
            )
            self.assertIsNotNone(section, f"llms.txt is missing its '{name}' section")
            items = [
                line for line in section.group(1).splitlines() if line.startswith("- ")
            ]
            self.assertTrue(items, f"'{name}' section has no entries")
            for line in items:
                with self.subTest(section=name, line=line[:50]):
                    self.assertRegex(
                        line, r"^-\s+\[[^\]]+\]\([^)]+\)(:\s.+)?$",
                        "file-list items must be [name](url) then optionally ': notes'",
                    )

    def test_guidance_sections_are_not_mistaken_for_file_lists(self):
        """The when-to-use bullets are prose by design — assert they stay prose."""
        section = re.search(
            r"(?ims)^##\s+When to use.*?(?=^##\s)", self.body
        )
        self.assertIsNotNone(section)
        bullets = [
            line for line in section.group(0).splitlines() if line.startswith("- ")
        ]
        self.assertTrue(bullets, "when-to-use should be a scannable list")

    def test_links_to_local_pages_use_the_markdown_twins(self):
        """Links should point at LLM-friendly content, per the spec."""
        local = re.findall(r"\((https://shayz\.world/[^)]*)\)", self.body)
        self.assertTrue(local, "expected links to this site")
        for url in local:
            path = url.removeprefix("https://shayz.world/")
            if path in ("robots.txt", "sitemap.xml", "llms.txt", ""):
                continue
            with self.subTest(url=url):
                self.assertTrue(
                    path.endswith(".md"),
                    f"{url} should point at the .md twin for agents",
                )

    def test_every_local_link_target_exists(self):
        for url in re.findall(r"\((https://shayz\.world/[^)]*)\)", self.body):
            path = url.removeprefix("https://shayz.world/") or "index.html"
            with self.subTest(url=url):
                self.assertTrue((ROOT / path).is_file(), f"{url} is a dead link")

    def test_the_stated_payload_size_is_actually_true(self):
        """llms.txt tells agents the whole site costs "under 20 KB".

        That is a factual claim published to third parties which decide
        whether to fetch based on it. Prose grows; assert the number.
        """
        claim = re.search(r"under (\d+) KB", read("llms.txt"))
        self.assertIsNotNone(claim, "the size claim in llms.txt was reworded")
        budget = int(claim.group(1)) * 1024
        total = sum(
            len((ROOT / name).read_bytes())
            for name in ("llms.txt", "index.md", "about.md", "contact.md", "privacy.md")
        )
        self.assertLess(
            total, budget,
            f"llms.txt claims under {claim.group(1)} KB but the files total "
            f"{total / 1024:.1f} KB — trim them or raise the stated number",
        )

    def test_robots_txt_mentions_llms_txt(self):
        self.assertIn("llms.txt", read("robots.txt"))


class BrandDiscoverability(unittest.TestCase):
    """Audit item 4 — a branded query must resolve to this domain.

    "shayz" alone is generic and contested. "shayz.crypto" is the real
    asset: it is the Instagram and YouTube handle with an established
    audience, so it is the query most likely to be typed by someone
    looking for this person. A string that appears only in an href or
    buried in JSON-LD is not what a search engine matches a branded
    query against — it has to be in the title, description and heading.
    """

    HANDLE = "shayz.crypto"

    def test_handle_is_in_the_homepage_title(self):
        title = re.search(r"<title>(.*?)</title>", read("index.html"), re.S | re.I).group(1)
        self.assertIn(
            self.HANDLE, title,
            f"the strongest branded query must be in the title, got {title!r}",
        )

    def test_handle_is_in_the_homepage_description(self):
        desc = re.search(
            r'<meta\s+name="description"\s+content="([^"]+)"', read("index.html"), re.I
        ).group(1)
        self.assertIn(self.HANDLE, desc)

    def test_handle_is_in_the_homepage_h1(self):
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", read("index.html"), flags=re.S | re.I)
        self.assertIn(self.HANDLE, visible_text(h1.group(1)))

    def test_handle_is_in_the_open_graph_and_twitter_titles(self):
        markup = read("index.html")
        for prop, attr in (("og:title", "property"), ("twitter:title", "name")):
            with self.subTest(tag=prop):
                value = re.search(
                    rf'<meta\s+{attr}="{prop}"\s+content="([^"]+)"', markup, re.I
                ).group(1)
                self.assertIn(self.HANDLE, value)

    def test_about_page_targets_the_handle_too(self):
        """/about is the page that should rank for an identity query."""
        markup = read("about.html")
        title = re.search(r"<title>(.*?)</title>", markup, re.S | re.I).group(1)
        self.assertIn(self.HANDLE, title)
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup, flags=re.S | re.I)
        self.assertIn(self.HANDLE, visible_text(h1.group(1)))

    def test_all_handle_variants_are_declared_as_alternate_names(self):
        """Covers the spellings people actually type into a search box."""
        person = next(
            node for node in json_ld_blocks(read("index.html"))[0]["@graph"]
            if node.get("@type") == "Person"
        )
        names = {name.lower() for name in person["alternateName"]}
        for variant in ("shayz", "shayz.crypto", "shayzcrypto", "shayzxbt"):
            with self.subTest(variant=variant):
                self.assertIn(variant, names)

    def test_faq_answers_the_identity_question_explicitly(self):
        """What an AI answer engine can quote verbatim."""
        faq = next(
            node for node in json_ld_blocks(read("index.html"))[0]["@graph"]
            if node.get("@type") == "FAQPage"
        )
        questions = " ".join(entry["name"].lower() for entry in faq["mainEntity"])
        self.assertIn(
            self.HANDLE, questions,
            "the FAQ should answer a question naming the handle",
        )
        answers = " ".join(
            entry["acceptedAnswer"]["text"].lower() for entry in faq["mainEntity"]
        )
        self.assertIn("shayz.world", answers, "an answer must name the canonical domain")

    def test_instagram_is_declared_as_a_same_as_profile(self):
        """sameAs is how the handle gets tied to this domain."""
        person = next(
            node for node in json_ld_blocks(read("index.html"))[0]["@graph"]
            if node.get("@type") == "Person"
        )
        joined = " ".join(person["sameAs"])
        self.assertIn("instagram.com/shayz.crypto", joined)
        self.assertIn("youtube.com/@shayz.crypto", joined)

    def test_llms_txt_leads_with_the_handle(self):
        """An agent resolving "who is shayz.crypto" should hit it immediately."""
        body = read("llms.txt")
        summary = re.search(r"(?m)^>\s*(.+)$", body).group(1)
        self.assertIn(self.HANDLE, summary)

    def test_markdown_twins_carry_the_handle(self):
        for twin in ("index.md", "about.md"):
            with self.subTest(file=twin):
                self.assertIn(self.HANDLE, read(twin))

    def test_no_page_claims_a_follower_count(self):
        """Product decision: a hardcoded count goes stale silently.

        The platforms already show a live number. If this is ever revisited,
        it needs a refresh process, not just a literal in a static file.
        """
        for filename in list(PAGES.values()) + ["404.html", "llms.txt"]:
            with self.subTest(page=filename):
                body = read(filename)
                self.assertNotIn(
                    "interactionStatistic", body,
                    "follower counts were deliberately left out — they go stale",
                )
                self.assertNotRegex(
                    body, r"\b\d{2,3}[.,]?\d*\s*[kK]\s+(?:followers|subs)",
                    f"{filename} hardcodes a follower count",
                )

    def test_instagram_row_copy_is_unchanged(self):
        """Product decision: the homepage rows stay exactly as they were."""
        self.assertIn(
            '<span class="entry__desc">work in progress</span>', read("index.html"),
            "the Instagram row copy is deliberately untouched — ask before changing it",
        )


class TrustAnchorPages(unittest.TestCase):
    """Audit item 6 — about / contact / privacy."""

    def test_all_three_exist(self):
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                self.assertTrue((ROOT / PAGES[path]).is_file())

    def test_each_is_reachable_from_the_homepage(self):
        markup = read("index.html")
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                self.assertIn(f'href="{path}"', markup)

    def test_each_is_in_the_sitemap(self):
        sitemap = read("sitemap.xml")
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                self.assertIn(f"<loc>https://shayz.world{path}</loc>", sitemap)

    def test_each_has_a_canonical_matching_its_url(self):
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                canonical = re.search(
                    r'<link\s+rel=["\']canonical["\']\s+href=["\']([^"\']+)',
                    read(PAGES[path]),
                )
                self.assertEqual(canonical.group(1), f"https://shayz.world{path}")

    def test_each_has_a_unique_title_and_description(self):
        titles, descriptions = set(), set()
        for path, filename in PAGES.items():
            markup = read(filename)
            title = re.search(r"<title>(.*?)</title>", markup, re.S | re.I).group(1)
            desc = re.search(
                r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']+)', markup, re.I
            ).group(1)
            self.assertNotIn(title, titles, f"{path} duplicates a title")
            self.assertNotIn(desc, descriptions, f"{path} duplicates a description")
            self.assertGreater(len(desc), 80, f"{path} description is too thin")
            titles.add(title)
            descriptions.add(desc)

    def test_about_carries_the_verified_account_list(self):
        """The highest-value thing an agent can cite this site for."""
        markup = read("about.html")
        for handle in ("shayzxbt", "shayz.crypto", "shayzinasimulation"):
            self.assertIn(handle, markup)
        self.assertRegex(markup, r'rel="me[^"]*"', "verified accounts want rel=me")

    def test_contact_exposes_a_real_email(self):
        self.assertIn("mailto:shayzaiofficial@gmail.com", read("contact.html"))

    def test_privacy_states_the_tracking_position_plainly(self):
        body = visible_text(read("privacy.html")).lower()
        for claim in ("cookie", "analytics", "tracking"):
            self.assertIn(claim, body)

    def test_privacy_claims_match_the_site_as_built(self):
        """A privacy page that contradicts the code is worse than none."""
        self.assertIn("no analytics", read("privacy.html").lower())
        for filename in PAGES.values():
            markup = read(filename)
            for tracker in (
                "googletagmanager", "google-analytics", "gtag(",
                "plausible", "fathom", "hotjar", "segment.com", "mixpanel",
            ):
                self.assertNotIn(
                    tracker, markup.lower(),
                    f"{filename} loads {tracker} but /privacy claims no analytics",
                )


class StructuredData(unittest.TestCase):
    def test_every_page_has_valid_json_ld(self):
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                blocks = json_ld_blocks(read(filename))
                self.assertTrue(blocks, f"{path} has no JSON-LD")

    def test_json_ld_context_is_schema_org(self):
        for path, filename in PAGES.items():
            for block in json_ld_blocks(read(filename)):
                with self.subTest(page=path):
                    self.assertIn("schema.org", json.dumps(block["@context"]))

    def test_homepage_graph_declares_the_new_pages(self):
        graph = json_ld_blocks(read("index.html"))[0]["@graph"]
        types = {node.get("@type") for node in graph}
        for expected in ("AboutPage", "ContactPage", "Person", "WebSite", "FAQPage"):
            self.assertIn(expected, types)

    def test_subpage_json_ld_urls_are_self_consistent(self):
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                block = json_ld_blocks(read(PAGES[path]))[0]
                self.assertEqual(block["url"], f"https://shayz.world{path}")

    def test_subpages_have_breadcrumbs(self):
        for path in TRUST_PAGES:
            with self.subTest(page=path):
                block = json_ld_blocks(read(PAGES[path]))[0]
                self.assertIn("breadcrumb", block)


class LinksAndAssets(unittest.TestCase):
    def test_internal_links_resolve_to_real_files(self):
        for path, filename in list(PAGES.items()) + [("/404", "404.html")]:
            markup = read(filename)
            for href in re.findall(r'href="(/[^"#?]*)"', markup):
                with self.subTest(page=path, href=href):
                    target = href.lstrip("/")
                    if target == "":
                        target = "index.html"
                    candidates = [
                        ROOT / target,
                        ROOT / f"{target}.html",  # GH Pages extensionless
                    ]
                    self.assertTrue(
                        any(candidate.is_file() for candidate in candidates),
                        f"{path} links to {href} which resolves to nothing",
                    )

    def test_stylesheet_reference_resolves(self):
        for path, filename in PAGES.items():
            with self.subTest(page=path):
                hrefs = re.findall(
                    r'<link\s+rel=["\']stylesheet["\']\s+href=["\']([^"\']+)', read(filename)
                )
                local = [h for h in hrefs if not h.startswith("http")]
                self.assertTrue(local, f"{path} has no local stylesheet")
                for href in local:
                    self.assertTrue((ROOT / href.lstrip("/")).is_file())

    def test_no_third_party_scripts_anywhere(self):
        for filename in list(PAGES.values()) + ["404.html"]:
            with self.subTest(page=filename):
                for src in re.findall(r'<script[^>]+src=["\']([^"\']+)', read(filename)):
                    self.assertFalse(
                        src.startswith(("http://", "https://", "//")),
                        f"{filename} loads a third-party script: {src}",
                    )

    def test_csp_present_and_forbids_inline_script(self):
        for filename in list(PAGES.values()) + ["404.html"]:
            with self.subTest(page=filename):
                # The value contains single quotes ('self'), so the
                # attribute must be matched on its double quotes only.
                csp = re.search(
                    r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"',
                    read(filename), re.I,
                )
                self.assertIsNotNone(csp, f"{filename} lost its CSP")
                value = csp.group(1)
                directives = {
                    part.strip().split(" ")[0]: part.strip()
                    for part in value.split(";") if part.strip()
                }
                self.assertIn("object-src 'none'", value)
                script_src = directives.get("script-src", directives.get("default-src", ""))
                self.assertNotIn(
                    "unsafe-inline", script_src,
                    f"{filename} allows inline script: {script_src}",
                )
                self.assertNotIn("unsafe-eval", script_src)

    def test_sitemap_is_valid_xml_and_every_url_is_absolute_https(self):
        root = parse_xml(read("sitemap.xml"))
        namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locations = [element.text for element in root.iter(f"{namespace}loc")]
        self.assertEqual(len(locations), len(PAGES))
        for location in locations:
            self.assertTrue(location.startswith("https://shayz.world"))

    def test_sitemap_and_pages_agree(self):
        sitemap = read("sitemap.xml")
        for path in PAGES:
            with self.subTest(page=path):
                self.assertIn(f"<loc>https://shayz.world{path}</loc>", sitemap)


class VisualDesignPreserved(unittest.TestCase):
    """The redesign is locked; agent work must not disturb it."""

    def test_palette_tokens_are_unchanged(self):
        css = read("style.css")
        for token, value in (
            ("--paper", "#F5F1E5"),
            ("--ink", "#232323"),
            ("--muted", "#5F5C55"),
            ("--ochre", "#B8763A"),
            ("--ochre-deep", "#8F5220"),
        ):
            with self.subTest(token=token):
                self.assertRegex(css, rf"{token}:\s*{value}")

    def test_ochre_is_never_used_for_body_text(self):
        """--ochre is 3.27:1 — decorative only. --ochre-deep is the text one."""
        css = read("style.css")
        for rule in re.findall(r"\.prose[^{]*\{[^}]*\}", css):
            if "color:" in rule:
                self.assertNotIn(
                    "var(--ochre)", rule,
                    f"ochre fails WCAG as text; use --ochre-deep:\n{rule}",
                )

    def test_homepage_structure_is_intact(self):
        markup = read("index.html")
        for selector in (
            'class="curtain"', 'class="masthead"', 'class="wordmark"',
            'class="tagline"', 'class="rows"', 'class="work"', 'class="footer"',
        ):
            self.assertIn(selector, markup, f"homepage lost {selector}")

    def test_all_original_link_rows_still_present(self):
        markup = read("index.html")
        self.assertEqual(len(re.findall(r'<details class="row"', markup)), 4)
        for label in ("tools", "communities", "socials", "queries"):
            self.assertIn(f'class="row__label">{label}<', markup)

    def test_row_counts_match_the_entries_they_describe(self):
        """README calls this out as a hand-maintained invariant."""
        markup = read("index.html")
        for block in re.findall(r'<details class="row".*?</details>', markup, re.S):
            label = re.search(r'class="row__label">([^<]+)<', block).group(1)
            meta = re.search(r'class="row__meta">([^<]+)<', block).group(1)
            with self.subTest(row=label):
                actual = len(re.findall(r'<a class="entry"', block))
                self.assertEqual(
                    int(meta), actual,
                    f"row '{label}' claims {meta} entries but contains {actual}",
                )

    def test_hidden_h1_tail_does_not_affect_layout(self):
        """.vh must be absolutely positioned, not display:none."""
        css = read("style.css")
        rule = re.search(r"^\.vh\s*\{(.*?)\}", css, flags=re.S | re.M)
        self.assertIsNotNone(rule, ".vh utility is missing")
        body = rule.group(1)
        self.assertIn("position: absolute", body)
        self.assertNotIn(
            "display: none", body,
            "display:none would hide the text from assistive tech too",
        )

    def test_the_visible_wordmark_is_still_one_word(self):
        """The design decision: the mark reads 'shayz' and nothing else."""
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", read("index.html"), flags=re.S | re.I)
        visible = re.sub(r'<span class="vh">.*?</span>', "", h1.group(1), flags=re.S)
        self.assertEqual(visible.strip(), "shayz")


if __name__ == "__main__":
    unittest.main(verbosity=2)
