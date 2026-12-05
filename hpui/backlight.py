"""HyperPixel backlight (gpio-backlight on GPIO19) via sysfs; needs `video` group."""
from pathlib import Path

BACKLIGHT = Path("/sys/class/backlight/backlight")


def set_backlight(on):
    try:
        level = (BACKLIGHT / "max_brightness").read_text().strip() if on else "0"
        (BACKLIGHT / "brightness").write_text(level)
    except OSError:
        pass  # not on the Pi (e.g. preview on a laptop)
