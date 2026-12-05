"""Round Home Assistant UI for the HyperPixel 2.1 Round (480x480).

A ring of circular buttons around the edge; the centre shows a clock with a
seconds ring of dots, the date and a few HA sensors. Tapping a button shows
its entity in the centre for a few seconds.
"""
import datetime as dt
import math
import time

import pygame
from pygame import gfxdraw

from .backlight import set_backlight
from .ha import ACTIVE_STATES, default_service
from .icons import Icons
from .theme import COLOUR_KEYS, NightSchedule
from .views import VIEW_TYPES

SIZE = 480
C = SIZE // 2
BUTTON_R = 34  # button radius
RING_R = C - 10 - BUTTON_R  # centre of the button ring
INNER_R = RING_R - BUTTON_R - 14  # free space in the middle
TOUCH_SLOP = 10  # extra radius that still counts as a hit
OVERLAY_SECONDS = 3
LONG_PRESS_SECONDS = 0.8  # hold the clock this long to turn the screen off
PENDING_SECONDS = 4


# Home Assistant weather conditions -> Material Design Icons
WEATHER_ICONS = {
    "clear-night": "mdi:weather-night",
    "cloudy": "mdi:weather-cloudy",
    "exceptional": "mdi:alert-circle-outline",
    "fog": "mdi:weather-fog",
    "hail": "mdi:weather-hail",
    "lightning": "mdi:weather-lightning",
    "lightning-rainy": "mdi:weather-lightning-rainy",
    "partlycloudy": "mdi:weather-partly-cloudy",
    "pouring": "mdi:weather-pouring",
    "rainy": "mdi:weather-rainy",
    "snowy": "mdi:weather-snowy",
    "snowy-rainy": "mdi:weather-snowy-rainy",
    "sunny": "mdi:weather-sunny",
    "windy": "mdi:weather-windy",
    "windy-variant": "mdi:weather-windy-variant",
}


def fmt_number(value, decimals):
    """Round numeric states (e.g. 19.4321 -> 19.4); leave text states alone."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{n:.{decimals}f}" if decimals else str(round(n))


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def disc(surf, colour, centre, r):
    x, y = int(centre[0]), int(centre[1])
    gfxdraw.filled_circle(surf, x, y, r, colour)
    gfxdraw.aacircle(surf, x, y, r, colour)


def ring(surf, colour, centre, r, width, inside):
    disc(surf, colour, centre, r)
    disc(surf, inside, centre, r - width)


def blit_centred(surf, img, centre):
    surf.blit(img, img.get_rect(center=(int(centre[0]), int(centre[1]))))


class UI:
    def __init__(self, cfg, ha, screen):
        self.cfg, self.ha, self.screen = cfg, ha, screen
        d, n = cfg["display"], cfg["night"]
        self.themes = {
            False: {k: tuple(d[k]) for k in COLOUR_KEYS},
            True: {k: tuple(n[k]) for k in COLOUR_KEYS},
        }
        self.night_schedule = NightSchedule(n["start"], n["end"])
        self.night = None
        self.update_theme()
        self.clock_rect = None  # where the big clock was drawn, for tap-to-toggle
        self.sleep_after = d["screen_off_after"]
        self.buttons = cfg["buttons"]
        n = max(len(self.buttons), 1)
        for i, b in enumerate(self.buttons):
            a = -math.pi / 2 + 2 * math.pi * i / n  # clockwise from the top
            b["pos"] = (C + RING_R * math.cos(a), C + RING_R * math.sin(a))
            b["view_objs"] = [VIEW_TYPES[v["type"]](self, v) for v in b["views"]]
        self.icons = Icons()
        self.font = {s: pygame.font.Font(None, s) for s in (22, 24, 26, 30, 36, 96)}
        self.view = None  # (button index, view index) while a view replaces the clock
        self.pressed = None  # index of button under the finger, or "clock"
        self.press_started = 0
        self.overlay = None  # (button, until)
        self.pending = {}  # entity -> (state before tap, until)
        self.awake, self.waking = True, False
        self.last_touch = time.monotonic()
        self.seen_version = -1
        self.dirty = True

    # --- state helpers -------------------------------------------------
    def state(self, entity):
        return self.ha.states.get(entity, {"state": "unknown", "attributes": {}})

    def name(self, b):
        return b["name"] or self.state(b["entity"])["attributes"].get("friendly_name") or b["fallback_name"]

    def current_view(self):
        if self.view is None:
            return None
        bi, vi = self.view
        return self.buttons[bi]["view_objs"][vi]

    def text_at(self, text, size, colour, pos, anchor="center", background=None):
        img = self.font[size].render(text, True, colour, background)
        self.screen.blit(img, img.get_rect(**{anchor: (int(pos[0]), int(pos[1]))}))

    def text_fit(self, text, sizes, colour, pos, max_width):
        """Draw text at the first font size in `sizes` that fits max_width."""
        for size in sizes:
            if self.font[size].size(text)[0] <= max_width:
                break
        self.text_at(text, size, colour, pos)

    def update_theme(self):
        """Switch day/night colours if the schedule or override says so."""
        night = self.night_schedule.is_night(dt.datetime.now())
        if night != self.night:
            self.night, self.dirty = night, True
            t = self.themes[night]
            self.bg, self.btn, self.accent = t["background"], t["button"], t["accent"]
            self.text, self.dim, self.warn, self.export = t["text"], t["dim"], t["warn"], t["export"]

    def on_clock(self, pos):
        return self.view is None and not self.overlay and self.clock_rect and self.clock_rect.collidepoint(pos)

    def hit(self, pos):
        for i, b in enumerate(self.buttons):
            if math.dist(pos, b["pos"]) <= BUTTON_R + TOUCH_SLOP:
                return i
        return None

    # --- input ----------------------------------------------------------
    def touch_down(self, pos):
        self.last_touch = time.monotonic()
        if not self.awake:  # first touch only wakes the screen
            self.awake, self.waking, self.dirty = True, True, True
            set_backlight(True)
            return
        self.pressed = self.hit(pos)
        if self.pressed is None and self.on_clock(pos):
            self.pressed = "clock"
        self.press_started = time.monotonic()
        self.dirty = True

    def touch_move(self, pos):
        if self.pressed == "clock" and not self.on_clock(pos):
            self.pressed = None  # slid off the clock: neither tap nor long-press

    def touch_up(self, pos):
        self.last_touch = time.monotonic()
        if self.waking:
            self.waking = False
            return
        if self.pressed == "clock":
            if self.on_clock(pos):  # short tap on the clock: toggle night mode
                self.night_schedule.toggle(dt.datetime.now())
                self.update_theme()
        elif self.pressed is not None and self.hit(pos) == self.pressed:
            self.activate(self.buttons[self.pressed])
        self.pressed, self.dirty = None, True

    def activate(self, b):
        if b["view_objs"]:  # cycle this button's views, then back to the clock
            bi = self.buttons.index(b)
            vi = self.view[1] + 1 if self.view and self.view[0] == bi else 0
            self.view = (bi, vi) if vi < len(b["view_objs"]) else None
            self.overlay = None
            if self.view:
                self.current_view().enter()
            return
        e = b["entity"]
        st = self.state(e)["state"]
        if b["service"]:
            domain, service = b["service"].split(".", 1)
        else:
            domain, service = default_service(e, st)
        self.ha.call_service(domain, service, {"entity_id": e, **b["data"]})
        now = time.monotonic()
        self.pending[e] = (st, now + PENDING_SECONDS)
        self.overlay = (b, now + OVERLAY_SECONDS)

    # --- per-frame housekeeping -----------------------------------------
    def tick(self):
        """Update timers; returns True if a redraw is needed."""
        now = time.monotonic()
        self.update_theme()
        if self.ha.version != self.seen_version:
            self.seen_version, self.dirty = self.ha.version, True
        for e, (before, until) in list(self.pending.items()):
            if now > until or self.state(e)["state"] != before:
                del self.pending[e]
                self.dirty = True
        if self.overlay and now > self.overlay[1]:
            self.overlay, self.dirty = None, True
        if self.view:
            self.current_view().tick(now)
        if self.pressed == "clock" and now - self.press_started >= LONG_PRESS_SECONDS:
            self.pressed = None  # long-press on the clock: screen off now
            self.sleep()
        if self.awake and self.sleep_after and now - self.last_touch > self.sleep_after:
            self.sleep()
        return self.awake and (self.dirty or bool(self.pending))

    def sleep(self):
        """Backlight off; the next touch only wakes the screen, on the main screen."""
        self.awake, self.view, self.overlay = False, None, None
        set_backlight(False)

    @property
    def animating(self):
        return bool(self.pending) or self.pressed is not None

    # --- drawing ----------------------------------------------------------
    def draw(self):
        s = self.screen
        s.fill(self.bg)
        view = self.current_view()
        if view and view.full_screen and not self.overlay:
            view.draw(s)
        else:
            self.draw_seconds()
            if self.overlay:
                self.draw_overlay(self.overlay[0])
            elif view:
                view.draw(s)
            else:
                self.draw_clock()
        for i, b in enumerate(self.buttons):
            self.draw_button(i, b)
        self.dirty = False

    def draw_button(self, i, b):
        if b["view_objs"]:  # view buttons light up while their view is showing
            st = "on" if self.view and self.view[0] == i else "off"
        else:
            st = self.state(b["entity"])["state"]
        on = st in ACTIVE_STATES
        missing = st in ("unavailable", "unknown", "missing") or not self.ha.online
        fill = self.accent if on else self.btn
        icon_col = self.bg if on else (self.dim if missing else self.text)
        r = BUTTON_R + (3 if i == self.pressed else 0)
        pos = b["pos"]
        if b["entity"] in self.pending:  # pulsing halo while HA catches up
            t = (math.sin(time.monotonic() * 8) + 1) / 2
            ring(self.screen, mix(self.bg, self.accent, 0.3 + 0.5 * t), pos, r + 6, 3, self.bg)
        disc(self.screen, fill, pos, r)
        if missing:
            ring(self.screen, self.warn, pos, r, 2, fill)
        img = self.icons.render(b["icon"], 40, icon_col)
        if img is None:
            img = self.font[30].render(self.name(b)[:2], True, icon_col)
        blit_centred(self.screen, img, pos)

    def draw_seconds(self):
        sec = time.localtime().tm_sec
        for i in range(60):
            a = -math.pi / 2 + 2 * math.pi * i / 60
            p = (C + INNER_R * math.cos(a), C + INNER_R * math.sin(a))
            if i == sec:
                disc(self.screen, self.accent, p, 4)
            else:
                disc(self.screen, mix(self.bg, self.dim, 0.6 if i < sec else 0.25), p, 2 if i % 5 else 3)

    def draw_clock(self):
        now = time.localtime()
        clock = self.font[96].render(time.strftime("%H:%M", now), True, self.text)
        self.clock_rect = clock.get_rect(center=(C, C - 30)).inflate(30, 20)
        blit_centred(self.screen, clock, (C, C - 30))
        date = time.strftime("%a %-d %b", now)
        blit_centred(self.screen, self.font[30].render(date, True, self.dim), (C, C + 25))
        if not self.ha.online:
            msg = f"Home Assistant: {self.ha.error}"[:28]
            blit_centred(self.screen, self.font[26].render(msg, True, self.warn), (C, C + 70))
            return
        self.draw_weather()
        for row, s in enumerate(self.cfg["centre"]["sensors"]):
            st = self.state(s["entity"])
            attrs = st["attributes"]
            label = s["name"] or attrs.get("friendly_name") or s["entity"].split(".", 1)[1].replace("_", " ")
            value = fmt_number(st["state"], s["decimals"])
            text = f"{label}  {value}{attrs.get('unit_of_measurement', '')}"
            blit_centred(self.screen, self.font[26].render(text[:26], True, self.text), (C, C + 65 + row * 28))

    def draw_weather(self):
        e = self.cfg["centre"]["weather"]
        if not e or e not in self.ha.states:
            return
        st = self.state(e)
        attrs = st["attributes"]
        if "temperature" not in attrs:
            return
        icon = self.icons.render(WEATHER_ICONS.get(st["state"], "mdi:weather-cloudy"), 40, self.accent)
        text = self.font[36].render(f"{fmt_number(attrs['temperature'], 1)}{attrs.get('temperature_unit', '')}", True, self.text)
        gap = 8
        width = (icon.get_width() + gap if icon else 0) + text.get_width()
        x, y = C - width // 2, C - 95
        if icon:
            self.screen.blit(icon, icon.get_rect(midleft=(x, y)))
            x += icon.get_width() + gap
        self.screen.blit(text, text.get_rect(midleft=(x, y)))

    def draw_overlay(self, b):
        st = self.state(b["entity"])
        on = st["state"] in ACTIVE_STATES
        col = self.accent if on else self.text
        img = self.icons.render(b["icon"], 96, col) or self.font[96].render(self.name(b)[:2], True, col)
        blit_centred(self.screen, img, (C, C - 45))
        blit_centred(self.screen, self.font[36].render(self.name(b)[:20], True, self.text), (C, C + 35))
        label = "…" if b["entity"] in self.pending else st["state"].replace("_", " ")
        blit_centred(self.screen, self.font[30].render(label, True, self.dim), (C, C + 70))


def run(cfg, ha, screenshot=None):
    pygame.init()
    screen = pygame.display.set_mode((SIZE, SIZE))
    pygame.mouse.set_visible(False)
    ui = UI(cfg, ha, screen)
    ha.start()
    set_backlight(True)

    if screenshot:
        deadline = time.monotonic() + 10  # let the first HA poll land
        while not ha.states and ha.error == "connecting" and time.monotonic() < deadline:
            time.sleep(0.1)
        ui.draw()
        mask = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)  # show the round viewable area
        mask.fill((40, 40, 40, 255))
        disc(mask, (0, 0, 0, 0), (C, C), C)
        screen.blit(mask, (0, 0))
        pygame.image.save(screen, screenshot)
        return

    last_sec = None
    while True:
        ev = pygame.event.wait(33 if ui.animating else 250)
        events = [ev] + pygame.event.get()
        for e in events:
            if e.type == pygame.QUIT:
                return
            if e.type == pygame.FINGERDOWN:
                ui.touch_down((e.x * SIZE, e.y * SIZE))
            elif e.type == pygame.FINGERUP:
                ui.touch_up((e.x * SIZE, e.y * SIZE))
            elif e.type == pygame.FINGERMOTION:
                ui.touch_move((e.x * SIZE, e.y * SIZE))
            elif e.type == pygame.MOUSEBUTTONDOWN and not e.touch:
                ui.touch_down(e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and not e.touch:
                ui.touch_up(e.pos)
        sec = int(time.time())
        if sec != last_sec:
            last_sec, ui.dirty = sec, True
        if ui.tick():
            ui.draw()
            pygame.display.flip()
