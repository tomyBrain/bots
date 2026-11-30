# bots

Small background bots for rhom. One directory per bot, each with its own
README and, where useful, a systemd user unit.

| bot | what it does |
| --- | --- |
| [teams-keepalive](teams-keepalive/) | Sends fake mouse activity inside the Teams web tab so your status stays Available while you work |
| [move-mouse](move-mouse/) | Nudges the real mouse pointer at random intervals, for when the browser is not running |
| [reddit-debate](reddit-debate/) | Drafts a reply to the Reddit comment you are looking at with a local LLM, in a browser panel you copy from |

## aiGel page

[index.html](index.html) is a one-page intro to aiGel, the virtual guardian
angel the bots talk to, with an animated angels scene in the portfolio style.
Open it directly in a browser, or serve it: `python3 -m http.server 8000`
and visit <http://localhost:8000>.

## Conventions

- one directory per bot, named after the bot
- each bot has a README with requirements, usage, and how to run it in the background
- stdlib only when possible; a userscript is allowed when the open page is the data source
- clear error message and non-zero exit when a dependency is missing
