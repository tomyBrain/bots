# reddit-debate

Drafts a reply to a Reddit post or comment with a local LLM, shows it in your
terminal, and posts it only after you approve it. Built for arguing with
someone in a thread without handing the keyboard to a model.

```
$ uv run ./reddit_debate.py https://reddit.com/r/foo/comments/abc/x/def456/ \
    --brief "push back on the study they cited"
r/foo • u/alice • 2h ago
> The study clearly shows ...
Draft (142 words):
...
[a]pprove  [e]dit  [r]egenerate  [s]kip  [o]pen  [q]uit >
```

## How it works

1. Parse the URL, fetch the post and the target comment plus its parent chain.
2. Pull subreddit rules that mention bots, AI, self-promotion, or spam.
3. Build a prompt under the model's context budget and ask the LLM.
4. Show the target and the draft. Approve, edit in `$EDITOR`, regenerate with
   feedback, or skip.
5. Post through the Reddit API as the bot account, then log the permalink.

Deleting a reply, voting, posting on a schedule, and finding threads on its own
are deliberately not included.

## Requirements

- Python 3.11+ and [uv](https://docs.astral.sh/uv/) (`praw` and `python-dotenv`
  are installed from the script's inline metadata)
- A dedicated Reddit account and a **script** app
- aigel, with the VM up and `sudo -u puga` working. The default transport
  reads `/etc/aigel/llama.key` and calls `/run/aigel/aigel.sock` as `puga`.
  Any OpenAI-compatible HTTP endpoint also works with `llm.transport = "http"`.

## Setup

### 1. Reddit app

Create a script app at <https://www.reddit.com/prefs/apps>:

- redirect URI: `http://localhost:8080`
- note the client ID (under the app name) and the secret

### 2. Config

```sh
mkdir -p ~/.config/reddit-debate
cp config.example.toml ~/.config/reddit-debate/config.toml
chmod 600 ~/.config/reddit-debate/config.toml
$EDITOR ~/.config/reddit-debate/config.toml
```

Fill in `client_id`, `client_secret`, and `username`. The aigel key is read by
`puga` at call time, so it does not need to go into the config.

### 3. Authorize the account

```sh
uv run ./reddit_debate.py auth
```

Open the printed URL, approve the app, and the refresh token is written to
`~/.config/reddit-debate/refresh_token` (mode 600). This keeps 2FA on the bot
account. If you prefer a password, set `reddit.password` instead.

### 4. Start aigel

The bot calls the VM through the unix socket as `puga`, so only the VM needs to
be up:

```sh
aigel up
sudo -u puga true        # prompts for your password if needed
```

The bot runs the equivalent of:

```sh
sudo -u puga bash -c '
  key=$(cat /etc/aigel/llama.key) || exit 1
  exec curl -sS -f --unix-socket /run/aigel/aigel.sock \
    http://localhost/v1/chat/completions \
    -H "Authorization: Bearer $key" \
    -H "Content-Type: application/json" \
    -d @-'
```

sudo prompts on the terminal, so this works interactively. For a passwordless
setup (cron, systemd), add a `NOPASSWD` rule for `puga`.

The old 47821 socat bridge is only needed with `llm.transport = "http"`.

### 5. Check everything

```sh
uv run ./reddit_debate.py doctor
```

It checks the config, calls `/v1/models` through the selected transport, and
reads the Reddit identity.

## Usage

```sh
uv run ./reddit_debate.py <url>                       # interactive draft + review
uv run ./reddit_debate.py <url> -b "ask for a source" # give the model a direction
uv run ./reddit_debate.py <url> --dry-run             # draft only, never post
uv run ./reddit_debate.py <url> --dry-run --print-prompt -v
```

Run with no arguments to paste the URL at a prompt.

| key | action |
| --- | --- |
| `a` | approve, confirm, and post |
| `e` | edit the draft in `$VISUAL`/`$EDITOR` |
| `r` | regenerate using your feedback |
| `s` | skip this target |
| `o` | open the thread in a browser |
| `q` | quit |

Flags: `--force` bypasses the "already replied" history check, `--model`
overrides the configured model, `--config` points at another config file.

History is appended to `~/.local/state/reddit-debate/history.jsonl`.

## Config notes

- `reply.max_words` limits the draft; `reply.max_chars` limits the prompt. The
  default aigel model has a 4096-token window, so keep it conservative.
- `reply.disclose_ai = true` appends
  `*Full disclosure*: <model> helps me draft my replies - please be kind to it.`
  to every reply. `<model>` is `AIGEL`/`AIGEL_MODEL` (default `אלהיםδαίμων`).
  Some subreddits require disclosure; the bot's profile bio can carry it too.
- `llm.transport = "aigel"` uses `sudo -u puga` plus the unix socket.
  `transport = "http"` uses `base_url` and `api_key` like a normal
  OpenAI-compatible endpoint.
- `llm.enable_thinking = false` asks Qwen3-style models not to emit a reasoning
  block. Set it to `true` only if your server rejects `chat_template_kwargs`.
- Environment variables override the file: `REDDIT_CLIENT_ID`,
  `REDDIT_CLIENT_SECRET`, `REDDIT_USERNAME`, `REDDIT_USER_AGENT`,
  `REDDIT_PASSWORD`, `REDDIT_REFRESH_TOKEN`, `AIGEL_TRANSPORT`,
  `AIGEL_SUDO_USER`, `AIGEL_SOCKET`, `AIGEL_KEY_FILE`, `AIGEL_BASE_URL`,
  `AIGEL_API_KEY`, `AIGEL_MODEL` (or `AIGEL`).
- A `.env` next to the script or in `~/.config/reddit-debate/` is loaded when
  `python-dotenv` is available. `.env*` is gitignored.

## Caveats

- The installed model is `qwen3-4b-q4_k_m`. It is fast enough for a draft but
  not a great debater; upgrade with `aigel model fetch` / `aigel model use`
  when you want better arguments.
- The aigel transport runs `sudo -u puga`, so sudo may prompt for your
  password. In a non-interactive context (cron, systemd), add a `NOPASSWD`
  rule for `sudo -u puga` or run `sudo -v` first.
- New or low-karma bot accounts are often auto-filtered by subreddit
  automod. That is Reddit, not this script.
- The tool refuses locked/archived threads, deleted comments, and replying to
  your own comment. It prints matching bot/AI subreddit rules on the review
  screen, but it does not enforce them for you.
- One reply per run, human-approved. Do not point it at a queue and walk away;
  that is how accounts get banned.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests cover URL parsing, prompt trimming, thinking/quote cleanup, config
precedence, history keys, and the aigel sudo/curl command. They do not touch
Reddit; the HTTP test uses a local fake endpoint.
