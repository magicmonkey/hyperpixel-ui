"""Material Design Icons (the `mdi:` names Home Assistant uses) for pygame.

The font and its name->codepoint CSS are downloaded once with
`python -m hpui --fetch-icons` into hpui/assets/.
"""
import re
import urllib.request
from pathlib import Path

import pygame

ASSETS = Path(__file__).parent / "assets"
MDI_VERSION = "7.4.47"
MDI_BASE = f"https://cdn.jsdelivr.net/npm/@mdi/font@{MDI_VERSION}"
FILES = {
    "mdi.ttf": f"{MDI_BASE}/fonts/materialdesignicons-webfont.ttf",
    "mdi.css": f"{MDI_BASE}/css/materialdesignicons.css",
}

DOMAIN_ICONS = {
    "light": "mdi:lightbulb",
    "switch": "mdi:toggle-switch",
    "input_boolean": "mdi:toggle-switch",
    "fan": "mdi:fan",
    "scene": "mdi:palette",
    "script": "mdi:script-text",
    "automation": "mdi:robot",
    "lock": "mdi:lock",
    "cover": "mdi:window-shutter",
    "media_player": "mdi:speaker",
    "climate": "mdi:thermostat",
    "button": "mdi:gesture-tap-button",
    "input_button": "mdi:gesture-tap-button",
}


def fetch():
    ASSETS.mkdir(exist_ok=True)
    for name, url in FILES.items():
        print(f"Downloading {url}")
        urllib.request.urlretrieve(url, ASSETS / name)


class Icons:
    def __init__(self):
        self.codepoints = {}
        self._fonts = {}
        self._cache = {}
        css = ASSETS / "mdi.css"
        if css.exists() and (ASSETS / "mdi.ttf").exists():
            pattern = r'\.mdi-([a-z0-9-]+)::before\s*\{\s*content:\s*"\\([0-9A-Fa-f]+)"'
            for name, cp in re.findall(pattern, css.read_text()):
                self.codepoints[name] = int(cp, 16)
        else:
            print("Icon font missing; run `python -m hpui --fetch-icons`. Using text labels.")

    def _font(self, size):
        if size not in self._fonts:
            self._fonts[size] = pygame.font.Font(str(ASSETS / "mdi.ttf"), size)
        return self._fonts[size]

    def render(self, icon, size, colour):
        """Render `mdi:name` as a surface (cached), or None if unknown."""
        key = (icon, size, tuple(colour))
        if key not in self._cache:
            cp = self.codepoints.get((icon or "").removeprefix("mdi:"))
            self._cache[key] = None if cp is None else self._font(size).render(chr(cp), True, colour)
        return self._cache[key]
