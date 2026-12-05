# CLAUDE.md

Guidance for Claude Code sessions working on this repo. See README.md for what
hpui is and how it's configured; this file covers how to work on it safely.

## What this is

`hpui` is a pygame touch UI for a Raspberry Pi Zero 2 W with a Pimoroni
HyperPixel 2.1 Round (480×480, round). A ring of circular buttons around the
edge controls Home Assistant (HA) entities; the centre shows a clock, weather
and sensors, or a "view" (history graph, camera still). The Pi is only a
frontend: all automation lives in HA.

## Where the code runs

- **Develop on the Mac** (this repo, branch `main`). The repo is the source of
  truth. It uses **SHA-256 object format** (converted from SHA-1 on
  2026-12-05; the pre-conversion `.git` is at `~/hyperpixel-git-sha1-backup`).
- **Run on the Pi**: `ssh admin@10.1.2.32` (passwordless sudo). The app lives in
  `/home/admin/test/` (`hpui/` package + `config.toml`), with a venv at
  `/home/admin/test/.venv` built on the system Python 3.13 with
  `--system-site-packages`.
- **Deploy** by copying, then restarting the service:
  ```sh
  scp -q hpui/*.py admin@10.1.2.32:test/hpui/
  scp -q config.toml config.example.toml admin@10.1.2.32:test/   # if changed
  ssh admin@10.1.2.32 'sudo systemctl restart hpui'
  ```
- hpui runs as the systemd service `hpui` (`deploy/hpui.service`, enabled at
  boot). **Never start a second copy by hand while the service runs**: both
  fight over the display. Stop the service first if you need the screen.
  Logs: `journalctl -u hpui`.
- `config.toml` (the live config: HA URL, entity ids) is gitignored but kept in
  the Mac working copy; deploy it from there. The HA token is only on the Pi at
  `~/.config/hpui/token` (mode 600). Never copy it off the Pi, print it, or
  commit it; read it on the Pi when you need to call HA.

## Hard-won platform facts (don't relearn these)

- **pygame must be Debian's `python3-pygame`.** The PyPI wheel's SDL has no
  `kmsdrm` backend ("kmsdrm not available"). That's why the venv uses system
  site-packages and `pyproject.toml` has no dependencies. Don't `uv add pygame`
  on the Pi.
- **No X/Wayland.** The Pi boots to `multi-user.target`; SDL draws via KMS/DRM.
  On Wayland-free KMSDRM you must keep pumping events or nothing updates.
- **Touch comes from the kernel** (`edt-ft5x06`, input device "generic
  ft5x06") as SDL `FINGER*` events with x/y normalised 0–1 (multiply by 480).
  The old `hyperpixel2r` Python library is obsolete here; don't reintroduce it.
- **Display stack is custom, in `/boot/firmware/config.txt`**: the stock
  `vc4-kms-dpi-hyperpixel2r` overlay can't do touch (its touch I2C shares
  GPIO10/11 with the panel's SPI). Instead: `vc4-kms-dpi-generic` + `dtparam`
  timings, a custom `hyperpixel2r-touch` overlay, and
  `hyperpixel2r-init.service` (Pimoroni's ST7701 init with a /dev/gpiomem
  shim; sources in `~admin/hp2r/` on the Pi). Backups:
  `config.txt.kms-stock`, `config.txt.bak`. Leave this alone unless asked;
  a mistake blanks the screen and needs a reboot to diagnose.
- **config.txt lines over ~98 chars are silently truncated**: split overlay
  params over several `dtparam=` lines.
- **Backlight**: `/sys/class/backlight/backlight/brightness` (0/1), writable by
  the `video` group; see `hpui/backlight.py`.
- Pi Zero 2 W is slow (~415 MB RAM). Steady state is ~15% of a core and
  ~130 MB RSS (mostly shared GL/DRM). Cache rendered icons/text, keep redraws to
  once a second unless animating, and do network/decoding in threads.
- The Pi's timezone is Europe/London; night mode uses local time.

## Code map

- `hpui/__main__.py`: CLI (`--demo`, `--screenshot PNG`, `--fetch-icons`,
  `--config`), signal handling, backlight off on exit.
- `hpui/app.py`: `UI` (state, touch handling, drawing) and the main loop.
  Touch flow: `touch_down`/`touch_move`/`touch_up` → `activate`; `tick()`
  handles timers and returns whether to redraw; `draw()` renders everything.
- `hpui/views.py`: `GraphView` (time-weighted history graph, signed values,
  refresh every 60 s) and `CameraView` (still refreshed every 10 s, greyscale at
  night). Register new view types in `VIEW_TYPES` here **and** in
  `config.VIEW_TYPES`.
- `hpui/ha.py`: stdlib-only REST client. Polls configured entities in a thread;
  `version` increments on change so the UI knows to redraw. `run_async` for
  one-off fetches; `DemoHomeAssistant` fakes everything.
- `hpui/config.py`: TOML loading, defaults (including day and night colours),
  validation. `entities(cfg)` lists everything to poll.
- `hpui/theme.py`: `NightSchedule` (21:00–08:00 by default; a manual toggle
  holds until the next scheduled change).
- `hpui/icons.py`: Material Design Icons (`mdi:` names, as in HA) from a font
  downloaded by `--fetch-icons` into `hpui/assets/` (gitignored).

Current interactions worth preserving: tap a button = HA service call (default
by domain) or cycle its views then back to the clock; short tap on the big
clock = toggle night mode; long-press (0.8 s) on the clock = screen off; the
touch that wakes a sleeping screen is swallowed; idle 120 s = screen off.

## Testing

There's no test suite; verify like this:

- **Logic**: drive `UI` directly in a script with `SDL_VIDEODRIVER=dummy`,
  calling `touch_down`/`touch_up`/`tick` and asserting on state. Patch
  `hpui.app.set_backlight` to record calls.
- **Visuals**: render to PNG and look at it. Locally (no Pi needed):
  `PYTHONPATH=. uv run --no-project --python 3.13 --with pygame python -m hpui --config config.toml --demo --screenshot /tmp/x.png`
  (PyPI pygame is fine off-screen). With live HA data, run the same without
  `--demo` on the Pi and `scp` the PNG back.
- The screen and touch can't be seen or pressed remotely: tell the user what
  you couldn't verify on the real device.
- **Camera privacy**: camera stills are the user's private footage. Don't save,
  copy or view them; check camera code programmatically (image size, errors)
  and check layout with a generated test image instead.

## Working conventions

- **Commit to `main` after each new piece of functionality**, once it's
  verified and deployed. One focused commit per feature; message explains
  why. Don't push unless asked. The `gh` remote (GitHub) can't accept this
  SHA-256 repo, so pushes there will fail.
- Ask before changing the Pi's boot config, rebooting, or making
  system-level changes the user hasn't requested.
- Keep `config.example.toml` documenting every option when adding config, and
  keep README.md's layout section current.
- Shell quoting over `ssh '...'`: an apostrophe in a heredoc breaks the remote
  command and can run text as local commands. For anything non-trivial, write
  the file locally and `scp` it.
- In `ssh ... && git commit` chains, a final `grep` that matches nothing exits
  1 and silently skips the commit; end remote commands with `; true` or
  commit separately.
