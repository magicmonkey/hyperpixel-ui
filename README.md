# hpui: Home Assistant frontend for a HyperPixel 2.1 Round

A touch UI for a Raspberry Pi with a Pimoroni HyperPixel 2.1 Round (480×480)
display. A ring of circular buttons around the edge controls Home Assistant
entities; the centre shows a clock, weather and sensors, or a view such as a
power graph or a camera still.

It draws straight to the display with pygame/SDL's KMS/DRM backend (no X or
Wayland) and reads touch from the kernel touchscreen driver.

## Running

On the Pi (Debian's `python3-pygame` is needed, as the PyPI wheel lacks KMS/DRM
support, so the venv uses system site-packages):

```sh
python -m hpui --fetch-icons   # once: download the Material Design Icons font
python -m hpui                 # run on the display
python -m hpui --demo          # fake Home Assistant states
python -m hpui --screenshot out.png   # render one frame off-screen
```

### Starting at boot

`deploy/hpui.service` runs hpui as a systemd service (as `admin`, from
`/home/admin/test`), after the panel init service, restarting it if it exits:

```sh
sudo install -m 644 deploy/hpui.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now hpui
sudo systemctl restart hpui    # after deploying changes
journalctl -u hpui -f          # logs
```

## Configuration

Copy `config.example.toml` to `config.toml` (or `~/.config/hpui/config.toml`)
and list your buttons, centre sensors and views. Put a Home Assistant
long-lived access token in `~/.config/hpui/token` or `$HA_TOKEN`; without one
the UI runs in demo mode.

`config.toml`, the token and the downloaded icon font are not committed.

## Layout

- `hpui/app.py`: UI, drawing and touch handling
- `hpui/views.py`: graph and camera views
- `hpui/ha.py`: Home Assistant REST client (standard library only) and demo mode
- `hpui/config.py`: config loading and defaults
- `hpui/theme.py`: day/night colours and the night-mode schedule
- `hpui/icons.py`: `mdi:` icon font support
- `hpui/backlight.py`: backlight control via sysfs
