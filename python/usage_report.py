"""Freiwillige Tagesmeldung. Ein Radio entspricht einem gemeinsamen Datenordner."""
import json
import logging
import os
import threading
from datetime import datetime, timezone
from http.client import HTTPSConnection
from pathlib import Path

log = logging.getLogger(__name__)


def utc_day():
    return datetime.now(timezone.utc).date().toordinal()


def send(payload):
    # Kein Browser, keine Cookies, keine Weiterleitungen an andere Empfänger.
    conn = HTTPSConnection("blarks.de", timeout=6)
    try:
        conn.request("POST", "/radio/aktiv", json.dumps(payload).encode(),
                     {"Content-Type": "application/json"})
        return conn.getresponse().status == 204
    finally:
        conn.close()


class Reporter:
    def __init__(self, path, version):
        self.path = Path(path)
        self.version = version
        self.lock = threading.Lock()
        self.wake = threading.Event()

    def _load(self):
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(state, dict) or type(state.get("enabled")) is not bool:
            raise ValueError("Ungültige Entscheidung")
        return state

    def _save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)

    def preference(self, action="status"):
        with self.lock:
            state = self._load()
            show = False
            if action == "claim" and not state:
                # Bereits vor dem Anzeigen ablegen. Auch ein zweiter Browser,
                # Schließen oder ein Neustart dürfen die Frage nicht wiederholen.
                state = {"enabled": False, "pending": True}
                self._save(state)
                show = True
            elif action in ("yes", "no", "on", "off"):
                if action in ("yes", "no") and not state.get("pending"):
                    raise ValueError("Frage bereits erledigt")
                state.pop("pending", None)
                state["enabled"] = action in ("yes", "on")
                self._save(state)
                self.wake.set()
            elif action not in ("status", "claim"):
                raise ValueError("Unbekannte Auswahl")
            return {"show": show, "enabled": state.get("enabled", False)}

    def tick(self):
        with self.lock:
            state = self._load()
            day = utc_day()
            if state.get("enabled") is not True or state.get("attempt", 0) >= day:
                return
            last = state.get("last")
            # Selbst bei Verbindungsabbruch nicht erneut senden. Der Empfänger
            # könnte schon gezählt haben. Eine Installations-ID entfällt so.
            state["attempt"] = day
            self._save(state)
            payload = {"version": self.version, "gap": min(30, day-last) if last else 0,
                       "long": day-state.get("first", day) >= 90}
            if send(payload):
                state.setdefault("first", day)
                state["last"] = day
                self._save(state)
            else:
                log.warning("Tagesmeldung nicht angenommen. Neuer Versuch morgen.")

    def _loop(self):
        while True:
            self.wake.clear()
            try:
                self.tick()
            except Exception:
                log.warning("Freiwillige Tagesmeldung nicht möglich.", exc_info=True)
            self.wake.wait(300)

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="tagesmeldung").start()
