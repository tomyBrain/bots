# teams-keepalive

Keeps your Teams web status on **Available** without touching your mouse.

Teams marks you Away after about 5 minutes without keyboard or mouse input.
This userscript sends a fake `mousemove` every 30-120 seconds, which Teams
counts like a real one. The cursor never moves, so you can keep working.

Verified on Teams web in Firefox: the snippet keeps you Available; without it
you go Away after ~5 minutes.

## Install

1. Install [Violentmonkey](https://addons.mozilla.org/firefox/addon/violentmonkey/)
   (or Tampermonkey).
2. Open the dashboard, click **+**, and paste the contents of
   `teams_keepalive.user.js`.
3. Save, then reload the Teams tab.

It runs on `teams.microsoft.com` and `teams.cloud.microsoft`, once per tab.

## Check it works

Leave Teams in a background tab (or another workspace) and use the computer for
ten minutes. Check your status from your phone. From the page console you can
also inspect it:

```js
__teamsKeepalive.count   // pings so far
__teamsKeepalive.stop()
__teamsKeepalive.start()
```

## Notes

- Firefox must be running with the Teams tab open. That is true of the tab
  itself, so there is nothing extra to manage.
- If Firefox discards the tab under memory pressure
  (`browser.tabs.unloadOnLowMemory`), pings stop until you reopen it. Pin the
  tab if that happens.
- Some apps filter synthetic events; Teams web currently does not.
- Need presence while Firefox is closed? Use [move-mouse](../move-mouse/)
  instead, which moves the real pointer.
