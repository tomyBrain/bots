# bots

Small background bots for rhom. One directory per bot, each with its own
README and, where useful, a systemd user unit.

| bot | what it does |
| --- | --- |
| [move-mouse](move-mouse/) | Nudges the mouse pointer at random intervals so Teams web (or anything else watching for activity) keeps your status active |

## Conventions

- one directory per bot, named after the bot
- each bot has a README with requirements, usage, and how to run it in the background
- stdlib only when possible; no GUI, no browser extensions
- clear error message and non-zero exit when a dependency is missing
