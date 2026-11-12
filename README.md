# bots

Small background bots for rhom. One directory per bot, each with its own
README and, where useful, a systemd user unit.

| bot | what it does |
| --- | --- |
| [teams-keepalive](teams-keepalive/) | Sends fake mouse activity inside the Teams web tab so your status stays Available while you work |
| [move-mouse](move-mouse/) | Nudges the real mouse pointer at random intervals, for when the browser is not running |
| [reddit-debate](reddit-debate/) | Drafts a reply to a Reddit post or comment with a local LLM, shows it for approval, then posts it as your bot account |

## Conventions

- one directory per bot, named after the bot
- each bot has a README with requirements, usage, and how to run it in the background
- stdlib only when possible; no GUI, no browser extensions
- clear error message and non-zero exit when a dependency is missing
