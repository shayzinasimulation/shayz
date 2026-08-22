// ============================================================
// shayz.world
// Two jobs: lift the curtain, and stop the page lurching when
// one row closes as another opens.
//
// The accordion itself needs no JS — <details name="hub"> is
// natively one-open-at-a-time, and the height animation is CSS.
// ============================================================

(function () {
  'use strict';

  var CAP_MS    = 700;   // hard ceiling — fonts never stall the page
  var FLOOR_MS  = 180;   // below this the curtain reads as a flash
  var FADE_MS   = 520;   // must match the .curtain transition
  var INSTANT_MS = 120;  // repeat visit within the tab
  var SEEN_KEY  = 'shayz:seen';

  // ── scroll anchoring ─────────────────────────────────────
  // Exclusive <details> means opening a lower row collapses an
  // upper one in the same frame. Everything below the collapse
  // jumps up by its height, so the row you clicked slides out
  // from under the cursor. Correct scrollTop by the delta.
  //
  // Registered before the curtain logic and unconditionally —
  // it must survive the repeat-visit early return below.
  var rows = document.querySelectorAll('.row');

  Array.prototype.forEach.call(rows, function (row) {
    var summary = row.querySelector('.row__summary');
    if (!summary) return;

    summary.addEventListener('click', function () {
      // Only a row that is about to OPEN can displace anything.
      if (row.open) return;

      var openRow = document.querySelector('.row[open]');
      if (!openRow || openRow === row) return;

      // Is the collapsing row above the one being clicked?
      var openTop = openRow.getBoundingClientRect().top;
      var thisTop = row.getBoundingClientRect().top;
      if (openTop >= thisTop) return;

      var before = row.getBoundingClientRect().top;

      // Read after the browser has applied the state change.
      requestAnimationFrame(function () {
        var after = row.getBoundingClientRect().top;
        var delta = after - before;
        if (delta) window.scrollBy(0, delta);
      });
    });
  });

  // Esc closes whatever is open, and returns focus to its summary.
  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    var open = document.querySelector('.row[open]');
    if (!open) return;
    open.removeAttribute('open');
    var summary = open.querySelector('.row__summary');
    if (summary) summary.focus();
  });

  // ── the curtain ──────────────────────────────────────────
  var curtain = document.getElementById('curtain');
  if (!curtain) {
    document.body.classList.add('is-ready');
    return;
  }

  // sessionStorage throws outright in some privacy modes. A storage
  // failure must never be the reason an opaque overlay stays up.
  function seen() {
    try { return sessionStorage.getItem(SEEN_KEY) === '1'; }
    catch (e) { return false; }
  }
  function markSeen() {
    try { sessionStorage.setItem(SEEN_KEY, '1'); }
    catch (e) { /* private mode: it simply plays again next time */ }
  }

  var lifted = false;

  function lift(fadeMs) {
    if (lifted) return;
    lifted = true;
    markSeen();

    curtain.classList.add('is-lifting');
    document.body.classList.add('is-ready');

    // Remove it outright once faded — a stuck overlay can never be
    // allowed to eat clicks. Whichever fires first wins.
    var done = false;
    function drop() {
      if (done) return;
      done = true;
      curtain.classList.add('is-done');
      if (curtain.parentNode) curtain.parentNode.removeChild(curtain);
    }
    curtain.addEventListener('transitionend', drop, { once: true });
    setTimeout(drop, fadeMs + 80);
  }

  // Repeat visit in this tab: no curtain worth the name.
  if (seen()) {
    curtain.classList.add('is-instant');
    lift(INSTANT_MS);
    return;
  }

  // First visit: fonts ready or the cap, whichever lands first —
  // but never sooner than the floor, so it can't strobe.
  var started = Date.now();

  function liftWhenSettled() {
    var waited = Date.now() - started;
    var remaining = Math.max(0, FLOOR_MS - waited);
    setTimeout(function () { lift(FADE_MS); }, remaining);
  }

  setTimeout(liftWhenSettled, CAP_MS);

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(liftWhenSettled).catch(liftWhenSettled);
  } else {
    liftWhenSettled();
  }
})();
