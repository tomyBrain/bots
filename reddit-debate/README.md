# reddit-debate

Drafts a reply to the Reddit comment you are looking at, using a local LLM.
You review the draft in a small panel, copy it, and post it yourself.

No Reddit API, no OAuth, no app registration, no bot account. Reddit closed
self-service API access in 2025 and stopped accepting new access requests on
October 31, 2026, so a userscript that reads the page you already have open is
the only route that still works.

```
hover a comment on reddit.com  →  F2
┌─ reddit-debate ─────────────────────────────┐
│ u/alice · r/foo                             │
│ ┌─────────────────────────────────────────┐ │
│ │ The study says X, but the sample was... │ │
│ └─────────────────────────────────────────┘ │
│ 142 words · 2.1s                 [Copy]     │
└─────────────────────────────────────────────┘
```

## How it works

1. A Violentmonkey userscript reads the post, the target comment, and up to six
   parent comments from the page (new Reddit's `<shreddit-comment>` elements).
2. It POSTs that payload to `reddit_debate.py serve` on `127.0.0.1`.
3. The server builds a prompt, asks aigel, and returns the draft.
4. The panel shows it. **Copy** puts it on your clipboard; you paste it into
   Reddit. Nothing is submitted automatically.
5. The draft is also printed in the server's terminal.

## Requirements

- Linux with aigel running (the VM and `/run/aigel/aigel.sock`)
- Python 3.11+ and [uv](https://docs.astral.sh/uv/)
- Zen Browser (or Firefox) with [Violentmonkey](https://addons.mozilla.org/firefox/addon/violentmonkey/)
- New Reddit (`www.reddit.com`). Old Reddit's markup is not supported.

## Setup

### 1. aigel access

The key and socket are group-protected:

```
/run/aigel/aigel.sock   srw-rw---- root:aigel-clients
/etc/aigel/llama.key    -rw-r----- root:aigel-clients
```

Two ways to reach them:

- **No prompts:** ask an admin to add your user to `aigel-clients`
  (`usermod -aG aigel-clients "$USER"`, then log out and back in) and set
  `transport = "unix"`.
- **Without group changes:** keep `transport = "aigel"`. The server runs
  `sudo -u puga` and may ask for your password in its terminal. Leave the
  `serve` terminal visible.

### 2. Config

```sh
mkdir -p ~/.config/reddit-debate
cp config.example.toml ~/.config/reddit-debate/config.toml
chmod 600 ~/.config/reddit-debate/config.toml
$EDITOR ~/.config/reddit-debate/config.toml
```

### 3. Check it

```sh
uv run ./reddit_debate.py doctor
```

```
config: /home/you/.config/reddit-debate/config.toml (found)
userscript: /path/reddit-debate/userscript/reddit-debate.user.js (found)
llm:    aigel /run/aigel/aigel.sock
        models: /var/lib/aigel/current.gguf
        chat: ok ('pong', 0.4s)
token:  /home/you/.local/state/reddit-debate/token (created on first serve)
server: http://127.0.0.1:8787
```

`doctor` does a real one-word completion, so a bad model name fails here
instead of in the panel.

### 4. Run the server

```sh
uv run ./reddit_debate.py serve
```

Leave it running. It prints the install URL and creates
`~/.local/state/reddit-debate/token` (mode 600). The token is injected into the
served userscript, so you never copy it by hand.

### 5. Install the userscript

Open <http://127.0.0.1:8787/reddit-debate.user.js> in Zen. Violentmonkey shows
its install page; confirm. Re-open the same URL to update after pulling
changes.

The script runs on `https://www.reddit.com/*` only.

## Usage

1. Open a thread on new Reddit.
2. Hover the comment you want to answer (or select text inside it).
3. Press **F2**.
4. Read the draft. Edit it in the box if you like.
5. **Copy**, then paste into Reddit's reply box and submit manually.
6. **Regenerate** uses the feedback field plus the current draft.

`Esc` closes the panel. F2 is ignored while you are typing in a text box.

If there is no hovered comment and the URL is not a comment permalink, the
script targets the post itself.

## Config reference

| key | default | meaning |
| --- | --- | --- |
| `llm.transport` | `aigel` | `aigel` (sudo), `unix` (direct), or `http` |
| `llm.sudo_user` | `puga` | user for `transport = "aigel"` |
| `llm.socket` | `/run/aigel/aigel.sock` | aigel unix socket |
| `llm.key_file` | `/etc/aigel/llama.key` | key read by `puga` or by you |
| `llm.base_url` | `http://localhost/v1` | API prefix inside the socket |
| `llm.model` | `אלהיםδαίμων` | model name sent to aigel |
| `llm.max_tokens` | `400` | reply length ceiling |
| `llm.timeout` | `180` | seconds per request |
| `llm.enable_thinking` | `false` | ask Qwen3-style models to skip reasoning |
| `reply.max_words` | `180` | target length, shown in the panel |
| `reply.max_chars` | `9000` | prompt budget (aigel is ~4096 tokens) |
| `reply.disclose_ai` | `false` | append `*Full disclosure*: <model> helps me draft my replies - please be kind to it.` |
| `server.host` | `127.0.0.1` | keep it on localhost |
| `server.port` | `8787` | install URL and panel endpoint |

Environment overrides: `AIGEL_TRANSPORT`, `AIGEL_SUDO_USER`, `AIGEL_SOCKET`,
`AIGEL_KEY_FILE`, `AIGEL_BASE_URL`, `AIGEL_API_KEY`, `AIGEL_MODEL` (or
`AIGEL`), `REDDIT_DEBATE_HOST`, `REDDIT_DEBATE_PORT`,
`REDDIT_DEBATE_CONFIG`. A `.env` next to the script or in
`~/.config/reddit-debate/` is loaded when `python-dotenv` is available.

## Debugging

Draft from a saved payload without the browser:

```sh
uv run ./reddit_debate.py draft --file payload.json
```

The payload is what the userscript sends:

```json
{
  "url": "https://www.reddit.com/r/foo/comments/abc/title/def/",
  "subreddit": "r/foo",
  "post": {"id": "abc", "title": "...", "author": "op", "body": "..."},
  "target": {"id": "def", "author": "alice", "body": "...", "score": 5, "age": "2h ago"},
  "parents": [{"author": "bob", "body": "...", "age": "3h ago"}]
}
```

The server answers `POST /draft` with:

```json
{"draft": "...", "words": 142, "max_words": 180, "over_limit": false,
 "model": "אלהיםδαίμων", "seconds": 2.1, "seen_before": false, "target": "def"}
```

`/health` returns the model and transport. `/` is a small status page.

## Caveats

- **New Reddit only.** Reddit changes its markup; if the panel says "nothing to
  draft", the selectors need updating in the userscript.
- **No posting.** That is deliberate. Reddit's API path is closed, and this
  avoids automating a logged-in session.
- **The userscript reads the DOM.** One page, one keystroke, no crawling. It is
  not an officially supported integration; use it at human pace.
- **aigel is a small local model.** It is fine for a first draft, not a great
  debater. Check the subreddit's bot/AI rules before posting, and enable
  `reply.disclose_ai` where disclosure is required.
- The token is only as private as your local account; the server binds
  `127.0.0.1` and rejects requests without it.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

They cover payload validation, prompt trimming, draft cleanup, config
precedence, both aigel command shapes, and the server's token, size, and
error handling. No Reddit or model calls are made.
