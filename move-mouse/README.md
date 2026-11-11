# move-mouse

Keeps your Teams web status from flipping to **Away** by nudging the mouse
pointer every 3-240 seconds (random). Works for Slack web, or anything else
that treats mouse movement as activity.

It is headless: no window, no browser extension, no display connection. It
asks `ydotoold` to inject small pointer movements at the kernel level, so the
browser sees ordinary `mousemove` events, not synthetic DOM events.

```
$ ./move_mouse.py
16:43:26 INFO    starting: every 3-240s, in place, distance 4px
16:43:26 INFO    next nudge in 87.4s
```

## Requirements

- `ydotool` with the `ydotoold` daemon running (`pacman -S ydotool`,
  then `systemctl --user enable --now ydotool`)
- write access to `/dev/uinput` for `ydotoold`. The package ships a udev rule;
  log out and back in after installing.
- Python 3.10+ (stdlib only)
- optional: Hyprland. If `hyprctl` is reachable, the pointer is returned to its
  exact original position after each nudge.

## Usage

```
./move_mouse.py                        # nudge in place, every 3-240 s
./move_mouse.py --target 1200,300      # jump over the Teams tab, nudge, come back
./move_mouse.py --once -v              # one nudge, then exit
./move_mouse.py --min 30 --max 120     # tighter window, fewer movements
./move_mouse.py --distance 1           # almost invisible twitch
./move_mouse.py --with-key             # also send a Shift keypress
./move_mouse.py --dry-run -v           # see what it would do
```

| flag | default | meaning |
| --- | --- | --- |
| `--min` / `--max` | `3` / `240` | seconds between nudges (uniform random) |
| `--distance` | `4` | how far the pointer wanders, in pixels |
| `--target X,Y` | off | warp to this point before each nudge, then restore |
| `--spread` | `10` | random offset around `--target` |
| `--no-restore` | off | leave the pointer where it ends |
| `--with-key` | off | send a Shift press/release to the focused window |
| `--once` | off | nudge once and exit |
| `--dry-run` | off | log commands without running them |

Each nudge walks a small closed loop and returns to where it started, so it
never slowly drifts across the screen even without Hyprland.

## Teams web notes

- Keep the Teams tab open in Firefox. If the browser is closed, nothing helps.
- A `mousemove` only reaches the page when the pointer is **over the browser
  window**. If you park the cursor somewhere else, use `--target` with a point
  over the Teams tab:
  ```
  hyprctl cursorpos        # park the cursor over Teams, read the position
  ./move_mouse.py --target 1200,300
  ```
- Teams turns you Away after about 5 minutes without interaction, so keep
  `--max` under 290 or so. The default 240 leaves headroom.
- If Teams is still strict, add `--with-key` and keep the Teams window focused;
  keyboard events are a stronger presence signal than motion.
- Don't let Firefox discard the tab (memory pressure / tab unloading), or there
  is no page left to receive events.

## Run it in the background

### systemd user service (recommended)

```sh
mkdir -p ~/.config/systemd/user
cp move-mouse.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now move-mouse
journalctl --user -u move-mouse -f
```

`move-mouse.service` expects the repo at `~/bots`. Either clone it there or edit
`ExecStart` to the real path, and append flags there if you want them
(`--target 1200,300 --with-key`).

If you use `--target` or position restore under systemd, the service also needs
Hyprland's instance signature:

```sh
systemctl --user import-environment HYPRLAND_INSTANCE_SIGNATURE
```

Without it the script still works, it just cannot read or restore the exact
pointer position and falls back to the closed-loop jiggle.

Stop and remove:

```sh
systemctl --user disable --now move-mouse
rm ~/.config/systemd/user/move-mouse.service
```

### Without systemd

```sh
setsid -f ./move_mouse.py --target 1200,300 >/dev/null 2>&1
pkill -f move_mouse.py
```

## Caveat

This moves the real pointer, so the cursor will twitch on screen and in screen
shares. Use `--distance 1` to keep it subtle, or stop the service while sharing.
Keep the interval under Teams' 5 minute idle timeout, otherwise the bot is
pointless.
