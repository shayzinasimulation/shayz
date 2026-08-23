# shayz.world

Personal site for shayz — crypto tools, trading utilities, and iOS apps.
Four pages, no build step, no frameworks, no dependencies. Hand-written
HTML/CSS/JS served straight off GitHub Pages.

## Preview locally

    python3 tests/serve_like_pages.py 8000

Then open http://localhost:8000 — not the `index.html` file directly.
Over `file://` the strict `Content-Security-Policy` meta tag blocks the
stylesheet and script, and the web manifest fails to load, so the page
renders wrong. Always use a real HTTP server.

Use that script rather than `python3 -m http.server`: it adds the two
GitHub Pages behaviours the plain server lacks — extensionless URLs
(`/about` → `about.html`) and serving `404.html` with a real 404 — so
local output matches production.

## Layout

    index.html    the entire page — markup, meta/OG tags, JSON-LD
    about.html    who shayz is + the verified-account list
    contact.html  how to get in touch, incl. security reports
    privacy.html  data handling (there is almost none)
    404.html      real 404, with recovery links for agents
    style.css     all styles; design tokens live at the very top
    script.js     small progressive-enhancement bits (curtain, etc.)
    icons/        favicons, apple-touch-icon, site.webmanifest, og.png
    CNAME         shayz.world — tells GitHub Pages the custom domain
    robots.txt    allows all crawlers, points to the sitemap
    sitemap.xml   the four real pages
    llms.txt      agent guide: when to cite this site, and for what
    *.md          clean Markdown twin of each HTML page, for agents
    tests/        see below
    edge/         Cloudflare Worker, NOT deployed — see below

`about.html` is served at `/about` — GitHub Pages resolves extensionless
URLs to `.html` with a 200 and no redirect, so the clean path is the
canonical one. Don't add `about/index.html`; that would 301 `/about`.

## Agent readiness

Agents get three things beyond the HTML: `llms.txt` (what this site is
authoritative for, and explicitly what it is *not* — read the "when to
use" section before editing it), a `.md` twin of every page, and
`<link rel="alternate" type="text/markdown">` + `rel="describedby"` in
each page's head, which is the static discovery form from the llms.txt
v2 proposal.

**Editing a page means editing its twin.** `about.html` and `about.md`
carry the same prose; `tests/test_site.py` checks the twin exists, opens
with an H1, and holds no HTML, but it cannot tell you the wording has
drifted. Change both in the same commit.

One audit item is not satisfiable on this host: acceptmarkdown.com wants
`Accept: text/markdown` answered with `Content-Type: text/markdown` and
`Vary: Accept`. GitHub Pages serves static files and cannot set a header
or vary on a request header. `edge/negotiate.mjs` implements the whole
negotiation (q-values, 406, `Vary`) and is unit-tested, but it is inert
until the domain sits behind a proxy — its header comment has the steps.

## Tests

    python3 tests/test_site.py                  # structure, content, twins
    node --test tests/test_negotiation.mjs      # Accept negotiation logic
    python3 tests/serve_like_pages.py 8000      # local GitHub Pages emulator
    python3 tests/verify_live.py                # hit the deployed site
    python3 tests/verify_live.py --base http://localhost:8000

Run `verify_live.py` after every deploy; it checks status codes and
bodies rather than files, and exits non-zero on a real failure. The two
`XFAIL` lines under "markdown content negotiation" are the host
limitation above, not a regression.

Preview with `tests/serve_like_pages.py`, not `python3 -m http.server` —
the plain server 404s on `/about` and won't serve `404.html`, so both
would look broken locally while being fine in production.

## Editing links

Links are plain `<a class="entry">` elements written inline in
`index.html`, inside the `<details class="row">` sections (tools,
communities, socials) and the `selected work` section. There is no CMS,
no JSON registry, and no admin panel — edit the HTML.

Two things to keep in sync by hand when links change:

- the `<span class="row__meta">` count on a section's `<summary>`
- the `sameAs` array in the JSON-LD block at the bottom of `index.html`

## Design system

The palette, type stacks, shadows, and spacing scale are CSS custom
properties in the `:root` block at the top of `style.css`. Colour values
there are annotated with their measured contrast ratios against the
background; ochre is marked decorative-only and must not be used for
text. Change tokens there rather than hardcoding values further down.

## Deploying

Push to `main`. GitHub Pages publishes the repo root as-is, so anything
committed is publicly fetchable — see `.gitignore` before `git add -A`.
No third-party scripts or analytics: the CSP forbids them by design.
