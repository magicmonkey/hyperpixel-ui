"""Day/night colour themes and the night-time schedule."""
import datetime as dt

COLOUR_KEYS = ("background", "button", "accent", "text", "dim", "warn", "export")


def parse_hhmm(s):
    h, m = s.split(":")
    return dt.time(int(h), int(m))


class NightSchedule:
    """Night between `start` and `end` (e.g. 21:00-08:00, may cross midnight),
    with a manual override that lasts until the next scheduled change."""

    def __init__(self, start, end):
        self.start, self.end = parse_hhmm(start), parse_hhmm(end)
        self.override = None  # (night: bool, until: datetime)

    def scheduled(self, now):
        t = now.time()
        if self.start <= self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end

    def next_change(self, now):
        """The next datetime at which the schedule switches day<->night."""
        candidates = []
        for t in (self.start, self.end):
            when = dt.datetime.combine(now.date(), t)
            if when <= now:
                when += dt.timedelta(days=1)
            candidates.append(when)
        return min(candidates)

    def is_night(self, now):
        if self.override and now >= self.override[1]:
            self.override = None  # schedule takes over again
        return self.override[0] if self.override else self.scheduled(now)

    def toggle(self, now):
        self.override = (not self.is_night(now), self.next_change(now))
