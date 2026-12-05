"""Minimal Home Assistant REST client (standard library only).

Polls the configured entities in a background thread and calls services
without blocking the UI. `version` increments whenever anything visible
changes, so the UI knows when to redraw.
"""
import datetime as dt
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# Domains whose "on" state should light a button up.
ACTIVE_STATES = {"on", "open", "opening", "playing", "unlocked", "home"}


def default_service(entity_id, state):
    """The service a tap should call for this entity, as (domain, service)."""
    domain = entity_id.split(".", 1)[0]
    if domain in ("scene", "script"):
        return domain, "turn_on"
    if domain in ("button", "input_button"):
        return domain, "press"
    if domain == "automation":
        return "automation", "trigger"
    if domain == "lock":
        return "lock", "lock" if state == "unlocked" else "unlock"
    return "homeassistant", "toggle"


class HomeAssistant:
    def __init__(self, url, token, entities, poll_seconds=5):
        self.url = url.rstrip("/")
        self.token = token
        self.entities = list(dict.fromkeys(entities))
        self.poll_seconds = poll_seconds
        self.states = {}  # entity_id -> {"state": str, "attributes": dict}
        self.online = False
        self.error = "connecting"
        self.version = 0
        self._wake = threading.Event()

    def start(self):
        threading.Thread(target=self._poll_loop, daemon=True).start()

    def _request(self, method, path, body=None, raw=False):
        req = urllib.request.Request(
            self.url + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read() if raw else json.load(resp)

    def run_async(self, fn, callback):
        """Run fn() in a thread, then callback(result or exception) and redraw."""

        def run():
            try:
                result = fn()
            except Exception as e:  # reported to the view, which shows an error
                result = e
            callback(result)
            self.version += 1

        threading.Thread(target=run, daemon=True).start()

    def history(self, entity_id, hours):
        """[(unix time, float or None), ...] for the last `hours`, oldest first."""
        start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
        path = (
            f"/api/history/period/{urllib.parse.quote(start.isoformat())}"
            f"?filter_entity_id={entity_id}&minimal_response&no_attributes"
        )
        rows = self._request("GET", path)
        points = []
        for r in rows[0] if rows else []:
            try:
                v = float(r["state"])
            except ValueError:
                v = None  # unavailable / unknown
            points.append((dt.datetime.fromisoformat(r["last_changed"]).timestamp(), v))
        return points

    def camera_image(self, entity_id):
        """Current JPEG snapshot bytes from a camera entity."""
        return self._request("GET", f"/api/camera_proxy/{entity_id}", raw=True)

    def _fetch(self, entity_id):
        try:
            s = self._request("GET", f"/api/states/{entity_id}")
            return {"state": s["state"], "attributes": s.get("attributes", {})}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"state": "missing", "attributes": {}}
            raise

    def _poll_loop(self):
        while True:
            try:
                new = {e: self._fetch(e) for e in self.entities}
                online, error = True, None
            except urllib.error.HTTPError as e:
                new, online = self.states, False
                error = "bad token" if e.code == 401 else f"HTTP {e.code}"
            except (OSError, ValueError) as e:  # URLError is an OSError
                new, online = self.states, False
                error = getattr(e, "reason", None) or str(e)
            if new != self.states or online != self.online:
                self.states, self.online, self.error = new, online, error
                self.version += 1
            self._wake.wait(self.poll_seconds)
            self._wake.clear()

    def call_service(self, domain, service, data):
        """Fire-and-forget service call; refreshes states when it returns."""

        def run():
            try:
                self._request("POST", f"/api/services/{domain}/{service}", data)
            except (OSError, ValueError) as e:
                print(f"Service {domain}.{service} failed: {e}", flush=True)
            self._wake.set()

        threading.Thread(target=run, daemon=True).start()


class DemoHomeAssistant(HomeAssistant):
    """Fake Home Assistant for trying the UI without a server or token."""

    def __init__(self, entities, **_):
        super().__init__("http://demo", "", entities)
        self.online, self.error = True, None
        for i, e in enumerate(self.entities):
            domain = e.split(".", 1)[0]
            if domain == "sensor":
                unit = "%" if "humid" in e else "°C"
                state = "48" if unit == "%" else "7.5"
                self.states[e] = {"state": state, "attributes": {"unit_of_measurement": unit}}
            elif domain == "weather":
                attrs = {"temperature": 9.4, "temperature_unit": "°C"}
                self.states[e] = {"state": "partlycloudy", "attributes": attrs}
            elif domain == "lock":
                self.states[e] = {"state": "locked", "attributes": {}}
            else:
                self.states[e] = {"state": "on" if i % 3 == 0 else "off", "attributes": {}}

    def start(self):
        pass

    def history(self, entity_id, hours):
        now = time.time()
        return [
            (now - hours * 3600 + i * 300, 400 + 300 * math.sin(i / 9) ** 2 + (1800 if 80 < i < 92 else 0))
            for i in range(hours * 12)
        ]

    def camera_image(self, entity_id):
        raise OSError("no cameras in demo mode")

    def call_service(self, domain, service, data):
        e = data.get("entity_id")
        s = self.states.get(e)
        if s is None:
            return
        if service == "toggle":
            s["state"] = "off" if s["state"] == "on" else "on"
        elif service in ("lock", "unlock"):
            s["state"] = service + "ed"
        self.version += 1
