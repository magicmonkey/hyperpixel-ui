"""Views a button can switch the screen to: a history graph or a camera still."""
import io
import math
import time

import pygame

SIZE = 480
C = SIZE // 2


def nice_ceiling(x):
    """Round up to a tidy axis maximum: 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8 x 10^n."""
    if x <= 0:
        return 1
    mag = 10 ** math.floor(math.log10(x))
    for step in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if x <= step * mag:
            return step * mag
    return 10 * mag


def fmt_power(w, unit):
    """727 W, 3.2 kW; other units are shown as-is."""
    if unit == "W" and abs(w) >= 1000:
        return f"{w / 1000:.1f} kW"
    return f"{w:.0f} {unit}".strip()


def time_weighted(points, start, end, n):
    """Average a step-wise sensor history into n equal time buckets."""
    width = (end - start) / n
    total, dur = [0.0] * n, [0.0] * n
    for i, (t, v) in enumerate(points):
        t_next = points[i + 1][0] if i + 1 < len(points) else end
        a, b = max(t, start), min(t_next, end)
        if v is None or b <= a:
            continue
        k = int((a - start) // width)
        while a < b and k < n:
            edge = min(b, start + (k + 1) * width)
            total[k] += v * (edge - a)
            dur[k] += edge - a
            a, k = edge, k + 1
    return [total[k] / dur[k] if dur[k] else None for k in range(n)]


class GraphView:
    """Line/area graph of a numeric sensor over the last N hours, in the centre."""

    full_screen = False
    REFRESH = 60  # seconds between history refreshes while showing
    LEFT, RIGHT, TOP, BOTTOM = C - 120, C + 120, C - 50, C + 60

    def __init__(self, ui, spec):
        self.ui = ui
        self.entity = spec["entity"]
        self.hours = spec.get("hours", 12)
        self.name = spec.get("name")
        # Words for values above/below zero, e.g. "import"/"export" for a grid meter.
        self.positive = spec.get("positive")
        self.negative = spec.get("negative")
        self.buckets = None
        self.error = None
        self.next_fetch = 0

    def enter(self):
        self.next_fetch = 0
        self.tick(time.monotonic())

    def tick(self, now):
        if now >= self.next_fetch:
            self.next_fetch = now + self.REFRESH
            self.ui.ha.run_async(lambda: self.ui.ha.history(self.entity, self.hours), self._loaded)

    def _loaded(self, result):
        if isinstance(result, Exception):
            self.error = str(result)
            return
        end = time.time()
        n = (self.RIGHT - self.LEFT) // 2
        self.buckets = time_weighted(result, end - self.hours * 3600, end, n)
        self.error = None

    def draw(self, s):
        ui = self.ui
        st = ui.state(self.entity)
        unit = st["attributes"].get("unit_of_measurement", "")
        name = self.name or st["attributes"].get("friendly_name", self.entity)
        ui.text_at(name, 26, ui.dim, (C, C - 108))
        try:
            now_v = float(st["state"])
        except ValueError:
            now_v = None
        if now_v is not None:
            label = fmt_power(abs(now_v) if self.negative and now_v < 0 else now_v, unit)
            word = self.negative if now_v < 0 else self.positive
            colour = ui.export if now_v < 0 else ui.text
            ui.text_at(f"{label} {word}" if word else label, 36, colour, (C, C - 80))

        if self.buckets is None:
            msg = "History unavailable" if self.error else "Loading…"
            ui.text_at(msg, 26, ui.dim, (C, C + 5))
            return

        vals = [v for v in self.buckets if v is not None]
        hi = nice_ceiling(max(vals, default=0)) if max(vals, default=0) > 0 else 0
        lo = -nice_ceiling(-min(vals, default=0)) if min(vals, default=0) < 0 else 0
        if hi == lo:
            hi = 1
        L, R, T, B = self.LEFT, self.RIGHT, self.TOP, self.BOTTOM

        def y_of(v):
            return B - (v - lo) / (hi - lo) * (B - T)

        zero = y_of(0)
        grid = tuple(int(x * 0.6 + y * 0.4) for x, y in zip(ui.bg, ui.btn))
        for v in (hi, lo, (hi + lo) / 2):  # horizontal gridlines
            pygame.draw.line(s, grid, (L, y_of(v)), (R, y_of(v)))
        for h in range(0, self.hours + 1, 3):  # vertical gridline every 3 hours
            x = L + (R - L) * h / self.hours
            pygame.draw.line(s, grid, (x, T), (x, B))
        ui.text_at(fmt_power(hi, unit), 22, ui.dim, (L + 2, T - 10), anchor="midleft")

        xs = [L + 2 * i for i in range(len(self.buckets))]
        vs = [v or 0 for v in self.buckets]
        if len(xs) > 1:
            # Fill above zero in the accent colour, below zero (export) in green.
            for colour, clip in ((ui.accent, max), (ui.export, min)):
                pts = [(x, y_of(clip(v, 0))) for x, v in zip(xs, vs)]
                fill = tuple(int(a * 0.55 + b * 0.45) for a, b in zip(ui.bg, colour))
                pygame.draw.polygon(s, fill, [(xs[0], zero)] + pts + [(xs[-1], zero)])
            pygame.draw.aalines(s, ui.accent, False, [(x, y_of(v)) for x, v in zip(xs, vs)])
        pygame.draw.line(s, ui.dim, (L, zero), (R, zero))  # zero / baseline
        if lo < 0:
            ui.text_at(fmt_power(lo, unit), 22, ui.dim, (L + 2, B - 8), anchor="midleft", background=ui.bg)

        ui.text_at(f"-{self.hours}h", 22, ui.dim, (L, B + 14), anchor="midleft")
        ui.text_at(f"-{self.hours // 2}h", 22, ui.dim, (C, B + 14))
        ui.text_at("now", 22, ui.dim, (R, B + 14), anchor="midright")
        if not vals:
            return
        if lo < 0:  # signed: peak each way, e.g. "import 2.6 kW   export 1.8 kW"
            stats = (f"{self.positive or 'max'} {fmt_power(max(max(vals), 0), unit)}   "
                     f"{self.negative or 'min'} {fmt_power(-min(vals) if self.negative else min(vals), unit)}")
        else:
            stats = f"peak {fmt_power(max(vals), unit)}   avg {fmt_power(sum(vals) / len(vals), unit)}"
        ui.text_fit(stats, (24, 22), ui.text, (C, B + 42), 206)


class CameraView:
    """A still from a camera entity, filling the whole screen behind the buttons.

    The still is refreshed every `refresh` seconds (default 10) while showing;
    the previous still stays up until the next one has arrived.
    """

    full_screen = True

    def __init__(self, ui, spec):
        self.ui = ui
        self.entity = spec["entity"]
        self.name = spec.get("name")
        self.refresh = spec.get("refresh", 10)
        self.image = None
        self.night_image = None  # greyscale, darkened copy for night mode
        self.taken = None
        self.error = None
        self.loading = False
        self.next_fetch = 0

    def enter(self):
        self.image, self.error = None, None
        self.next_fetch = 0
        self.tick(time.monotonic())

    def tick(self, now):
        if now >= self.next_fetch and not self.loading:
            self.loading = True
            self.next_fetch = now + self.refresh
            self.ui.ha.run_async(self._fetch, self._loaded)

    def _fetch(self):
        img = pygame.image.load(io.BytesIO(self.ui.ha.camera_image(self.entity)), "snapshot.jpg")
        w, h = img.get_size()
        scale = SIZE / min(w, h)  # cover the square screen, crop the overflow
        img = pygame.transform.smoothscale(img, (max(SIZE, round(w * scale)), max(SIZE, round(h * scale))))
        return img.subsurface(pygame.Rect((img.get_width() - SIZE) // 2, (img.get_height() - SIZE) // 2, SIZE, SIZE)).copy()

    def _loaded(self, result):
        self.loading = False
        if isinstance(result, Exception):
            self.error = str(result)
        else:
            self.image, self.taken, self.night_image = result, time.localtime(), None

    def draw(self, s):
        ui = self.ui
        name = self.name or ui.state(self.entity)["attributes"].get("friendly_name", self.entity)
        if self.image is None:
            ui.text_at(name, 36, ui.text, (C, C - 20))
            msg = "Loading…" if self.loading else "Camera unavailable"
            ui.text_at(msg, 26, ui.dim, (C, C + 20))
            return
        if ui.night:
            if self.night_image is None:
                self.night_image = pygame.transform.grayscale(self.image)
                self.night_image.fill((90, 90, 90), special_flags=pygame.BLEND_MULT)
            s.blit(self.night_image, (0, 0))
        else:
            s.blit(self.image, (0, 0))
        label = ui.font[26].render(f"{name}  {time.strftime('%H:%M:%S', self.taken)}", True, ui.text)
        pill = label.get_rect(center=(C, C + 130)).inflate(24, 12)
        shade = pygame.Surface(pill.size, pygame.SRCALPHA)
        pygame.draw.rect(shade, (0, 0, 0, 150), shade.get_rect(), border_radius=pill.height // 2)
        s.blit(shade, pill)
        s.blit(label, label.get_rect(center=pill.center))


VIEW_TYPES = {"graph": GraphView, "camera": CameraView}
