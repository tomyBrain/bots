// ==UserScript==
// @name         reddit-debate drafter
// @namespace    reddit-debate.local
// @version      0.1.0
// @description  Draft a reply to the Reddit comment under the cursor with a local LLM.
// @match        https://www.reddit.com/*
// @match        https://reddit.com/*
// @grant        GM.xmlHttpRequest
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @connect      localhost
// @run-at       document-idle
// @inject-into  content
// @noframes
// ==/UserScript==

// Install this from http://127.0.0.1:8787/reddit-debate.user.js so the
// placeholders below are filled in. Editing them by hand also works.

(() => {
  "use strict";

  const ENDPOINT = "__ENDPOINT__";
  const TOKEN = "__TOKEN__";
  const HOTKEY = "F2";
  const MAX_PARENTS = 6;

  let lastComment = null;
  let ui = null;
  let lastPayload = null;

  const clean = (text, limit) => String(text || "").replace(/\s+\n/g, "\n").trim().slice(0, limit);
  const isInput = (el) =>
    el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));

  function commentOf(node) {
    if (!node) return null;
    const el = node.nodeType === 1 ? node : node.parentElement;
    return el && el.closest ? el.closest("shreddit-comment") : null;
  }

  document.addEventListener(
    "mouseover",
    (event) => {
      const comment = commentOf(event.target);
      if (comment) lastComment = comment;
    },
    true,
  );
  document.addEventListener(
    "click",
    (event) => {
      const comment = commentOf(event.target);
      if (comment) lastComment = comment;
    },
    true,
  );

  function scoreOf(value) {
    const match = String(value || "").replace(/,/g, "").match(/-?\d+/);
    return match ? Number(match[0]) : null;
  }

  function ageOf(el) {
    const time = el.querySelector("time");
    const raw =
      el.getAttribute("created-timestamp") ||
      el.getAttribute("created") ||
      (time && (time.getAttribute("datetime") || time.getAttribute("title")));
    const stamp = Date.parse(raw || "");
    if (Number.isNaN(stamp)) return "";
    const seconds = Math.max(0, Math.round((Date.now() - stamp) / 1000));
    if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))}m ago`;
    if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
    return `${Math.round(seconds / 86400)}d ago`;
  }

  function commentId(el) {
    const thing = el.getAttribute("thingid") || "";
    if (thing.startsWith("t1_")) return thing.slice(3);
    const match = (el.getAttribute("permalink") || "").match(
      /\/comments\/[^/]+\/[^/]+\/([a-z0-9]+)/i,
    );
    return match ? match[1] : "";
  }

  function commentData(el) {
    const body = el.querySelector('[slot="comment"]');
    return {
      id: commentId(el),
      author: el.getAttribute("author") || "[deleted]",
      body: clean(body ? body.innerText : el.innerText, 4000),
      score: scoreOf(el.getAttribute("score")),
      age: ageOf(el),
    };
  }

  function parentsOf(el) {
    const parents = [];
    let node = el.parentElement && el.parentElement.closest("shreddit-comment");
    while (node && parents.length < MAX_PARENTS) {
      parents.push(commentData(node));
      node = node.parentElement && node.parentElement.closest("shreddit-comment");
    }
    return parents.reverse();
  }

  function postData() {
    const post = document.querySelector("shreddit-post");
    const raw = (post && post.getAttribute("permalink")) || location.pathname;
    const permalink = raw.startsWith("http") ? new URL(raw).pathname : raw;
    const subreddit =
      (post && post.getAttribute("subreddit-prefix")) ||
      (permalink.match(/^\/r\/([^/]+)/) || [])[1] ||
      "";
    const body = post && post.querySelector('[slot="text-body"]');
    return {
      id: ((post && (post.getAttribute("id") || post.getAttribute("thingid"))) || "").replace(
        /^t3_/,
        "",
      ),
      title: (post && post.getAttribute("post-title")) || "",
      author: (post && post.getAttribute("author")) || "",
      body: clean(body ? body.innerText : "", 4000),
      score: scoreOf(post && post.getAttribute("score")),
      permalink,
      subreddit: subreddit.startsWith("r/") ? subreddit : subreddit ? `r/${subreddit}` : "",
    };
  }

  function targetComment() {
    const selection = window.getSelection();
    if (selection && selection.rangeCount) {
      const selected = commentOf(selection.anchorNode);
      if (selected) return selected;
    }
    if (lastComment && document.contains(lastComment)) return lastComment;
    const match = location.pathname.match(/\/comments\/[^/]+\/[^/]+\/([a-z0-9]+)/i);
    if (match) return document.querySelector(`shreddit-comment[thingid="t1_${match[1]}"]`);
    return null;
  }

  function collect() {
    const post = postData();
    const el = targetComment();
    if (!post.title && !el) return null;
    return {
      url: location.href,
      subreddit: post.subreddit,
      post,
      target: el ? commentData(el) : null,
      parents: el ? parentsOf(el) : [],
      feedback: "",
      previous_draft: "",
    };
  }

  function panel() {
    if (ui) return ui;
    const host = document.createElement("div");
    host.id = "reddit-debate-host";
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { all: initial; }
        .rd {
          position: fixed; right: 18px; bottom: 18px; z-index: 2147483647;
          width: min(460px, 92vw); max-height: 72vh; display: flex; flex-direction: column;
          background: Canvas; color: CanvasText; color-scheme: light dark;
          border: 1px solid color-mix(in srgb, CanvasText 22%, transparent);
          border-radius: 12px; box-shadow: 0 12px 40px rgba(0, 0, 0, .35);
          font: 13px/1.45 system-ui, sans-serif; overflow: hidden;
        }
        header { display: flex; align-items: center; gap: 8px; padding: 9px 12px;
                 border-bottom: 1px solid color-mix(in srgb, CanvasText 14%, transparent); }
        .name { font-weight: 600; }
        .meta { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                color: color-mix(in srgb, CanvasText 55%, transparent); font-size: 12px; }
        .x { margin-left: auto; background: none; border: 0; color: inherit;
             font-size: 18px; line-height: 1; cursor: pointer; }
        textarea { margin: 10px 12px 6px; min-height: 150px; resize: vertical;
                   background: Field; color: FieldText; padding: 9px 10px; font: inherit;
                   border: 1px solid color-mix(in srgb, CanvasText 18%, transparent);
                   border-radius: 8px; }
        .row { display: flex; gap: 8px; padding: 0 12px; font-size: 12px;
               color: color-mix(in srgb, CanvasText 60%, transparent); }
        .status { margin-left: auto; }
        .status.err { color: #d9534f; }
        .feedback { margin: 8px 12px 0; padding: 6px 8px; font: inherit;
                    background: Field; color: FieldText; border-radius: 8px;
                    border: 1px solid color-mix(in srgb, CanvasText 18%, transparent); }
        .buttons { display: flex; gap: 8px; padding: 10px 12px 12px; }
        button.act { padding: 6px 12px; font: inherit; cursor: pointer; border-radius: 8px;
                     background: ButtonFace; color: ButtonText;
                     border: 1px solid color-mix(in srgb, CanvasText 20%, transparent); }
        button.act.primary { font-weight: 600; }
        button.act:disabled { opacity: .45; cursor: default; }
      </style>
      <div class="rd">
        <header>
          <span class="name">reddit-debate</span>
          <span class="meta"></span>
          <button class="x" title="Close">×</button>
        </header>
        <textarea spellcheck="false" placeholder="Draft appears here"></textarea>
        <div class="row"><span class="count"></span><span class="status"></span></div>
        <input class="feedback" placeholder="Feedback for regenerate (optional)">
        <div class="buttons">
          <button class="act primary copy">Copy</button>
          <button class="act regen">Regenerate</button>
        </div>
      </div>`;
    document.documentElement.appendChild(host);
    const q = (selector) => root.querySelector(selector);
    ui = {
      host,
      meta: q(".meta"),
      box: q("textarea"),
      count: q(".count"),
      status: q(".status"),
      feedback: q(".feedback"),
      copy: q(".copy"),
      regen: q(".regen"),
    };
    q(".x").onclick = () => {
      host.style.display = "none";
    };
    ui.copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(ui.box.value);
      } catch {
        ui.box.select();
        document.execCommand("copy");
      }
      ui.status.className = "status";
      ui.status.textContent = "Copied";
    };
    ui.regen.onclick = regenerate;
    ui.box.addEventListener("input", updateCount);
    updateCount();
    return ui;
  }

  function updateCount() {
    if (!ui) return;
    const words = ui.box.value.trim() ? ui.box.value.trim().split(/\s+/).length : 0;
    const limit = ui && ui.limit;
    const over = limit && words > limit;
    ui.count.textContent = over ? `${words} words (over ${limit})` : `${words} words`;
    ui.count.style.color = over ? "#d9534f" : "";
  }

  function openPanel(payload) {
    lastPayload = payload;
    const p = panel();
    p.host.style.display = "block";
    p.meta.textContent = payload.target
      ? `u/${payload.target.author} · ${payload.subreddit || ""}`
      : payload.subreddit || "";
    p.status.className = "status";
    p.status.textContent = "Drafting…";
    p.box.value = "";
    p.box.disabled = true;
    p.limit = null;
    p.feedback.value = "";
    p.copy.disabled = true;
    p.regen.disabled = true;
    p.count.textContent = "";
    return p;
  }

  function showResult(p, result) {
    p.box.value = result.draft || "";
    p.box.disabled = false;
    p.limit = result.max_words || null;
    p.copy.disabled = false;
    p.regen.disabled = false;
    p.status.className = "status";
    const seconds = result.seconds != null ? ` · ${result.seconds}s` : "";
    const seen = result.seen_before ? " · seen before" : "";
    p.status.textContent = `${result.words || 0} words${seconds}${seen}`;
    updateCount();
  }

  function showError(p, message) {
    p.status.className = "status err";
    p.status.textContent = message;
    p.box.disabled = false;
  }

  function send(payload) {
    const body = JSON.stringify(payload);
    const headers = { "Content-Type": "application/json", "X-Draft-Token": TOKEN };
    const legacy = typeof GM_xmlhttpRequest === "function" ? GM_xmlhttpRequest : null;
    const modern = typeof GM !== "undefined" && GM && typeof GM.xmlHttpRequest === "function"
      ? GM.xmlHttpRequest.bind(GM)
      : null;
    const gm = legacy || modern;
    return new Promise((resolve, reject) => {
      if (gm) {
        gm({
          method: "POST",
          url: `${ENDPOINT}/draft`,
          headers,
          data: body,
          timeout: 240000,
          onload(response) {
            let data;
            try {
              data = JSON.parse(response.responseText);
            } catch {
              reject(new Error("unexpected server response"));
              return;
            }
            if (response.status >= 200 && response.status < 300) resolve(data);
            else reject(new Error(data.error || `HTTP ${response.status}`));
          },
          onerror: () => reject(new Error(`cannot reach ${ENDPOINT}; is serve running?`)),
          ontimeout: () => reject(new Error("the model took too long")),
        });
        return;
      }
      fetch(`${ENDPOINT}/draft`, { method: "POST", headers, body })
        .then(async (response) => {
          const data = await response.json();
          if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
          resolve(data);
        })
        .catch(reject);
    });
  }

  function draft(payload, p) {
    send(payload)
      .then((result) => showResult(p, result))
      .catch((error) => showError(p, error.message));
  }

  function regenerate() {
    if (!lastPayload) return;
    const p = panel();
    const payload = {
      ...lastPayload,
      feedback: p.feedback.value.trim(),
      previous_draft: p.box.value,
    };
    p.status.className = "status";
    p.status.textContent = "Redrafting…";
    p.box.disabled = true;
    p.copy.disabled = true;
    p.regen.disabled = true;
    draft(payload, p);
  }

  function run() {
    if (ENDPOINT.includes("__") || TOKEN.includes("__")) {
      const p = panel();
      p.host.style.display = "block";
      showError(p, "Install from http://127.0.0.1:8787/reddit-debate.user.js");
      return;
    }
    const payload = collect();
    if (!payload) {
      const p = panel();
      p.host.style.display = "block";
      showError(p, "Open a Reddit thread first.");
      return;
    }
    draft(payload, openPanel(payload));
  }

  window.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "Escape" && ui) {
        ui.host.style.display = "none";
        return;
      }
      const modified = event.ctrlKey || event.altKey || event.metaKey || event.shiftKey;
      if (event.key !== HOTKEY || modified) return;
      if (isInput(event.target)) return;
      event.preventDefault();
      event.stopPropagation();
      run();
    },
    true,
  );

  console.info("[reddit-debate] ready; hover a comment and press", HOTKEY);
})();
