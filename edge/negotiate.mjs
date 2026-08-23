/**
 * acceptmarkdown.com content negotiation for shayz.world
 * ============================================================
 * WHY THIS FILE EXISTS AND IS NOT YET DEPLOYED
 *
 * shayz.world is served by GitHub Pages, which serves static files and
 * offers no way to set a response header or vary a response on a request
 * header. `Vary: Accept` and `Content-Type: text/markdown` negotiation are
 * therefore impossible on the current host, no matter what is committed to
 * this repo. Committing the Markdown twins (/about.md and friends) gets
 * agents the clean content at a discoverable URL — that part works today,
 * and is what the llms.txt spec actually recommends — but an agent sending
 * `Accept: text/markdown` to `/about` still receives HTML.
 *
 * This worker closes that gap. It is a Cloudflare Worker that proxies the
 * origin and negotiates on Accept. Deploying it requires a DNS change and
 * a Cloudflare account, which is a decision for the site owner, so it
 * ships here inert, tested, and ready.
 *
 * ── To deploy ────────────────────────────────────────────────
 *  1. Add shayz.world to a Cloudflare account (free plan is sufficient).
 *  2. Replace the apex CNAME with the four GitHub Pages A records —
 *     185.199.108.153, .109.153, .110.153, .111.153 — proxied through
 *     Cloudflare. (This also fixes the apex-CNAME problem that currently
 *     makes the domain's TXT records invisible to public resolvers.)
 *  3. `npx wrangler deploy` with the wrangler.toml in this directory.
 *
 * ── What it implements ───────────────────────────────────────
 *  - RFC 9110 §12.5.1 Accept parsing, including q-values and q=0
 *    rejection, `text/*` and `*​/*` wildcards, and parameter stripping.
 *  - `Vary: Accept, Accept-Encoding` on every negotiable response, so a
 *    CDN can never serve the HTML variant to an agent asking for Markdown.
 *    This is the specific failure the audit flagged.
 *  - `Content-Type: text/markdown; charset=utf-8` when Markdown wins.
 *  - `406 Not Acceptable` when the client explicitly accepts neither
 *    text/html nor text/markdown.
 *  - `Link: rel="alternate"` / `rel="describedby"` headers, the header
 *    form of the discovery links already in the HTML.
 *
 * The pure functions are exported so tests/test_negotiation.mjs can run
 * them under plain Node with no Cloudflare runtime present.
 */

'use strict';

/** Paths that have a Markdown twin committed alongside the HTML. */
const MARKDOWN_TWINS = new Map([
  ['/', '/index.md'],
  ['/index.html', '/index.md'],
  ['/about', '/about.md'],
  ['/about.html', '/about.md'],
  ['/contact', '/contact.md'],
  ['/contact.html', '/contact.md'],
  ['/privacy', '/privacy.md'],
  ['/privacy.html', '/privacy.md'],
  ['/404.html', '/404.md'],
]);

/**
 * Parse an Accept header into a media-type → q-value map.
 * Per RFC 9110 §12.4.2, a missing q parameter means q=1, and a malformed
 * q is ignored rather than failing the whole header.
 */
function parseAccept(header) {
  const ranges = new Map();
  if (!header) return ranges;

  for (const part of header.split(',')) {
    const segments = part.trim().split(';');
    const type = segments.shift().trim().toLowerCase();
    if (!type) continue;

    let q = 1;
    for (const segment of segments) {
      const [rawKey, ...rest] = segment.split('=');
      if (rawKey.trim().toLowerCase() !== 'q') continue;
      const parsed = Number.parseFloat(rest.join('=').trim());
      if (Number.isFinite(parsed)) q = Math.min(Math.max(parsed, 0), 1);
    }
    // A repeated type keeps its highest q.
    const existing = ranges.get(type);
    if (existing === undefined || q > existing) ranges.set(type, q);
  }
  return ranges;
}

/**
 * Resolve the q-value that applies to a concrete media type, honouring
 * wildcards. Specific type beats `type/*` beats `*​/*` (RFC 9110 §12.5.1).
 */
function qualityFor(ranges, mediaType) {
  if (ranges.has(mediaType)) return ranges.get(mediaType);
  const [type] = mediaType.split('/');
  if (ranges.has(`${type}/*`)) return ranges.get(`${type}/*`);
  if (ranges.has('*/*')) return ranges.get('*/*');
  return undefined;
}

/**
 * Decide which representation to serve.
 * Returns 'markdown', 'html', or 'none' (→ 406).
 *
 * Ties go to HTML: browsers send `text/html,...,*​/*;q=0.8` and must never
 * be handed a Markdown download. Markdown wins only when strictly
 * preferred, which is what `Accept: text/markdown` produces.
 */
function selectVariant(acceptHeader, { hasMarkdown }) {
  const ranges = parseAccept(acceptHeader);

  // No Accept header at all means "anything" — serve HTML.
  if (ranges.size === 0) return 'html';

  const qMarkdown = hasMarkdown ? qualityFor(ranges, 'text/markdown') : undefined;
  const qHtml = qualityFor(ranges, 'text/html');

  const mdOk = qMarkdown !== undefined && qMarkdown > 0;
  const htmlOk = qHtml !== undefined && qHtml > 0;

  if (!mdOk && !htmlOk) return 'none';
  if (!mdOk) return 'html';
  if (!htmlOk) return 'markdown';
  return qMarkdown > qHtml ? 'markdown' : 'html';
}

/** Build the llms.txt-spec discovery Link header for a path. */
function linkHeader(markdownPath) {
  const parts = [];
  if (markdownPath) parts.push(`<${markdownPath}>; rel="alternate"; type="text/markdown"`);
  parts.push('</llms.txt>; rel="describedby"');
  return parts.join(', ');
}

async function handleRequest(request, fetchImpl) {
  const url = new URL(request.url);
  const markdownPath = MARKDOWN_TWINS.get(url.pathname) ?? null;

  // Requests for the .md files themselves: label them correctly and let
  // caches know the URL is not negotiated.
  if (url.pathname.endsWith('.md')) {
    const response = await fetchImpl(request);
    const headers = new Headers(response.headers);
    headers.set('Content-Type', 'text/markdown; charset=utf-8');
    headers.set('Link', '</llms.txt>; rel="describedby"');
    return new Response(response.body, { status: response.status, headers });
  }

  const variant = selectVariant(request.headers.get('Accept'), {
    hasMarkdown: Boolean(markdownPath),
  });

  if (variant === 'none') {
    return new Response(
      '# 406 Not Acceptable\n\n' +
        'This URL can be served as `text/html` or `text/markdown`.\n' +
        'See https://shayz.world/llms.txt\n',
      {
        status: 406,
        headers: {
          'Content-Type': 'text/markdown; charset=utf-8',
          Vary: 'Accept, Accept-Encoding',
          Link: linkHeader(markdownPath),
        },
      },
    );
  }

  if (variant === 'markdown') {
    const mdUrl = new URL(url);
    mdUrl.pathname = markdownPath;
    const upstream = await fetchImpl(new Request(mdUrl, request));
    const headers = new Headers(upstream.headers);
    headers.set('Content-Type', 'text/markdown; charset=utf-8');
    headers.set('Vary', 'Accept, Accept-Encoding');
    headers.set('Link', linkHeader(markdownPath));
    headers.set('Content-Location', markdownPath);
    return new Response(upstream.body, { status: upstream.status, headers });
  }

  // HTML: pass through, but still advertise the alternate and vary on
  // Accept so a cached HTML copy is never reused for a Markdown request.
  const upstream = await fetchImpl(request);
  const headers = new Headers(upstream.headers);
  headers.set('Vary', 'Accept, Accept-Encoding');
  headers.set('Link', linkHeader(markdownPath));
  return new Response(upstream.body, { status: upstream.status, headers });
}

export default {
  fetch(request) {
    return handleRequest(request, (req) => fetch(req));
  },
};

export { MARKDOWN_TWINS, handleRequest, linkHeader, parseAccept, qualityFor, selectVariant };
