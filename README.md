# shayz.world

Personal site for shayz — crypto tools, trading utilities, and iOS apps.
One page, no build step, no frameworks, no dependencies. Hand-written
HTML/CSS/JS served straight off GitHub Pages.

## Preview locally

    python3 -m http.server 8000

Then open http://localhost:8000 — not the `index.html` file directly.
Over `file://` the strict `Content-Security-Policy` meta tag blocks the
stylesheet and script, and the web manifest fails to load, so the page
renders wrong. Always use a real HTTP server.

## Layout

    index.html    the entire page — markup, meta/OG tags, JSON-LD
    style.css     all styles; design tokens live at the very top
    script.js     small progressive-enhancement bits (curtain, etc.)
    icons/        favicons, apple-touch-icon, site.webmanifest, og.png
    CNAME         shayz.world — tells GitHub Pages the custom domain
    robots.txt    allows all crawlers, points to the sitemap
    sitemap.xml   one entry: https://shayz.world/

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
