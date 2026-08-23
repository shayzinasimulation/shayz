/**
 * Tests for the Accept-negotiation logic in ../edge/negotiate.mjs
 *
 * Run: node --test tests/
 *
 * These cover the behaviour the audit flagged as failing — markdown
 * negotiation and `Vary: Accept` — plus the RFC 9110 edge cases that are
 * easy to get wrong (q=0 rejection, wildcard precedence, ties).
 * No Cloudflare runtime needed: handleRequest takes an injected fetch.
 */

import { strict as assert } from 'node:assert';
import { test } from 'node:test';

import {
  handleRequest,
  linkHeader,
  parseAccept,
  qualityFor,
  selectVariant,
} from '../edge/negotiate.mjs';

const HAS_MD = { hasMarkdown: true };
const NO_MD = { hasMarkdown: false };

// ── parseAccept ────────────────────────────────────────────────────────

test('parseAccept: defaults a missing q to 1', () => {
  assert.equal(parseAccept('text/markdown').get('text/markdown'), 1);
});

test('parseAccept: reads explicit q-values', () => {
  const ranges = parseAccept('text/html;q=0.9, text/markdown;q=0.4');
  assert.equal(ranges.get('text/html'), 0.9);
  assert.equal(ranges.get('text/markdown'), 0.4);
});

test('parseAccept: is case-insensitive and tolerates whitespace', () => {
  assert.equal(parseAccept('  TEXT/Markdown ;Q=0.5 ').get('text/markdown'), 0.5);
});

test('parseAccept: ignores a malformed q rather than dropping the type', () => {
  assert.equal(parseAccept('text/markdown;q=banana').get('text/markdown'), 1);
});

test('parseAccept: clamps q into [0,1]', () => {
  assert.equal(parseAccept('text/html;q=9').get('text/html'), 1);
  assert.equal(parseAccept('text/html;q=-3').get('text/html'), 0);
});

test('parseAccept: keeps the highest q for a repeated type', () => {
  assert.equal(parseAccept('text/html;q=0.2, text/html;q=0.8').get('text/html'), 0.8);
});

test('parseAccept: returns an empty map for a missing header', () => {
  assert.equal(parseAccept(null).size, 0);
  assert.equal(parseAccept('').size, 0);
});

// ── qualityFor: wildcard precedence ────────────────────────────────────

test('qualityFor: exact type beats both wildcards', () => {
  const ranges = parseAccept('text/markdown;q=0.9, text/*;q=0.5, */*;q=0.1');
  assert.equal(qualityFor(ranges, 'text/markdown'), 0.9);
});

test('qualityFor: text/* applies when the exact type is absent', () => {
  const ranges = parseAccept('text/*;q=0.6, */*;q=0.1');
  assert.equal(qualityFor(ranges, 'text/markdown'), 0.6);
});

test('qualityFor: */* is the last resort', () => {
  assert.equal(qualityFor(parseAccept('*/*;q=0.3'), 'text/markdown'), 0.3);
});

test('qualityFor: undefined when nothing matches', () => {
  assert.equal(qualityFor(parseAccept('application/json'), 'text/markdown'), undefined);
});

// ── selectVariant ──────────────────────────────────────────────────────

test('selectVariant: bare `Accept: text/markdown` wins markdown', () => {
  assert.equal(selectVariant('text/markdown', HAS_MD), 'markdown');
});

test('selectVariant: no Accept header serves HTML', () => {
  assert.equal(selectVariant(null, HAS_MD), 'html');
});

test('selectVariant: a real browser Accept string serves HTML', () => {
  const browser =
    'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8';
  assert.equal(selectVariant(browser, HAS_MD), 'html');
});

test('selectVariant: markdown must strictly beat html — a tie goes to html', () => {
  assert.equal(selectVariant('text/markdown;q=0.8, text/html;q=0.8', HAS_MD), 'html');
});

test('selectVariant: higher-q markdown wins', () => {
  assert.equal(selectVariant('text/markdown;q=1.0, text/html;q=0.5', HAS_MD), 'markdown');
});

test('selectVariant: q=0 rejects a type outright', () => {
  // html explicitly refused, markdown acceptable → markdown
  assert.equal(selectVariant('text/html;q=0, text/markdown', HAS_MD), 'markdown');
  // markdown explicitly refused → html
  assert.equal(selectVariant('text/markdown;q=0, text/html', HAS_MD), 'html');
});

test('selectVariant: neither type acceptable → 406', () => {
  assert.equal(selectVariant('application/json', HAS_MD), 'none');
  assert.equal(selectVariant('text/html;q=0, text/markdown;q=0', HAS_MD), 'none');
});

test('selectVariant: never picks markdown for a path with no twin', () => {
  assert.equal(selectVariant('text/markdown', NO_MD), 'none');
  assert.equal(selectVariant('text/markdown, text/html;q=0.1', NO_MD), 'html');
});

test('selectVariant: */* alone serves HTML (curl default)', () => {
  assert.equal(selectVariant('*/*', HAS_MD), 'html');
});

// ── linkHeader ─────────────────────────────────────────────────────────

test('linkHeader: advertises the twin and the llms.txt', () => {
  const value = linkHeader('/about.md');
  assert.match(value, /<\/about\.md>; rel="alternate"; type="text\/markdown"/);
  assert.match(value, /<\/llms\.txt>; rel="describedby"/);
});

test('linkHeader: omits alternate when there is no twin', () => {
  const value = linkHeader(null);
  assert.ok(!value.includes('rel="alternate"'));
  assert.match(value, /rel="describedby"/);
});

// ── handleRequest: the header contract the audit checks ────────────────

/** Minimal origin stub: records what was fetched, returns canned bodies. */
function stubOrigin(calls) {
  return async (request) => {
    const url = new URL(request.url);
    calls.push(url.pathname);
    const isMd = url.pathname.endsWith('.md');
    return new Response(isMd ? '# Markdown twin\n' : '<!DOCTYPE html><h1>HTML</h1>', {
      status: 200,
      headers: { 'Content-Type': isMd ? 'text/plain' : 'text/html; charset=utf-8' },
    });
  };
}

test('handleRequest: Accept: text/markdown returns text/markdown + Vary: Accept', async () => {
  const calls = [];
  const response = await handleRequest(
    new Request('https://shayz.world/about', { headers: { Accept: 'text/markdown' } }),
    stubOrigin(calls),
  );

  assert.equal(response.status, 200);
  assert.equal(response.headers.get('Content-Type'), 'text/markdown; charset=utf-8');
  // The exact fix the audit asked for:
  assert.match(response.headers.get('Vary'), /\bAccept\b/);
  assert.match(response.headers.get('Vary'), /\bAccept-Encoding\b/);
  assert.equal(response.headers.get('Content-Location'), '/about.md');
  assert.deepEqual(calls, ['/about.md'], 'must fetch the twin, not the HTML');
  assert.match(await response.text(), /Markdown twin/);
});

test('handleRequest: a browser still gets HTML, and it still varies on Accept', async () => {
  const calls = [];
  const response = await handleRequest(
    new Request('https://shayz.world/about', {
      headers: { Accept: 'text/html,application/xhtml+xml,*/*;q=0.8' },
    }),
    stubOrigin(calls),
  );

  assert.equal(response.status, 200);
  assert.match(response.headers.get('Content-Type'), /text\/html/);
  // Without this, a CDN could hand this cached HTML to an agent wanting markdown.
  assert.match(response.headers.get('Vary'), /\bAccept\b/);
  assert.deepEqual(calls, ['/about']);
});

test('handleRequest: the homepage negotiates to /index.md', async () => {
  const calls = [];
  const response = await handleRequest(
    new Request('https://shayz.world/', { headers: { Accept: 'text/markdown' } }),
    stubOrigin(calls),
  );
  assert.equal(response.headers.get('Content-Type'), 'text/markdown; charset=utf-8');
  assert.deepEqual(calls, ['/index.md']);
});

test('handleRequest: unsupported type returns 406 with Vary: Accept', async () => {
  const response = await handleRequest(
    new Request('https://shayz.world/about', { headers: { Accept: 'application/json' } }),
    stubOrigin([]),
  );
  assert.equal(response.status, 406);
  assert.match(response.headers.get('Vary'), /\bAccept\b/);
  assert.equal(response.headers.get('Content-Type'), 'text/markdown; charset=utf-8');
});

test('handleRequest: a .md URL is typed as markdown directly', async () => {
  const response = await handleRequest(
    new Request('https://shayz.world/about.md'),
    stubOrigin([]),
  );
  assert.equal(response.headers.get('Content-Type'), 'text/markdown; charset=utf-8');
  assert.match(response.headers.get('Link'), /rel="describedby"/);
});

test('handleRequest: every page advertises its markdown twin via Link', async () => {
  for (const [path, twin] of [
    ['/', '/index.md'],
    ['/about', '/about.md'],
    ['/contact', '/contact.md'],
    ['/privacy', '/privacy.md'],
  ]) {
    const response = await handleRequest(
      new Request(`https://shayz.world${path}`, { headers: { Accept: 'text/html' } }),
      stubOrigin([]),
    );
    assert.match(
      response.headers.get('Link'),
      new RegExp(`<${twin.replace('.', '\\.')}>; rel="alternate"`),
      `${path} should advertise ${twin}`,
    );
  }
});
