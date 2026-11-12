// ==UserScript==
// @name         Teams Keepalive
// @namespace    rhom/bots
// @version      1.0.0
// @description  Fake mouse activity so Teams web stays Available
// @match        https://teams.microsoft.com/*
// @match        https://teams.cloud.microsoft/*
// @run-at       document-idle
// @grant        none
// ==/UserScript==

// Teams marks you Away after ~5 minutes without input. We send a mousemove
// every 30-120 seconds, which it counts like a real one. The cursor never moves.
(() => {
  if (window.__teamsKeepalive) return; // already running in this tab

  const MIN_MS = 30_000;
  const MAX_MS = 120_000;

  let timer = null;
  let count = 0;

  function ping() {
    // A drifting point in the middle of the page, like a hand on the mouse.
    const x = innerWidth / 2 + (Math.random() - 0.5) * 40;
    const y = innerHeight / 2 + (Math.random() - 0.5) * 40;
    const target = document.elementFromPoint(x, y) || document.body;
    const opts = {
      bubbles: true,
      cancelable: true,
      view: window,
      clientX: x,
      clientY: y,
      movementX: 1,
      movementY: 0,
    };

    target.dispatchEvent(new MouseEvent('mousemove', opts));
    if (window.PointerEvent) {
      target.dispatchEvent(new PointerEvent('pointermove', opts));
    }
    count++;
  }

  function schedule() {
    const wait = MIN_MS + Math.random() * (MAX_MS - MIN_MS);
    timer = setTimeout(() => {
      ping();
      schedule();
    }, wait);
  }

  schedule();

  window.__teamsKeepalive = {
    get count() {
      return count;
    },
    stop() {
      clearTimeout(timer);
      timer = null;
    },
    start() {
      if (!timer) schedule();
    },
  };
})();
