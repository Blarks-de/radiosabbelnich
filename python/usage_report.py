"""Freiwillige Tagesmeldung oder ein einzelner Ping. Ein Radio entspricht einem gemeinsamen Datenordner."""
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
    conn = HTTPSConnection("radiosabbelnich.de", timeout=6)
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
        if (type(state.get("once", False)) is not bool or
                type(state.get("geo", False)) is not bool or
                (state["enabled"] and state.get("once"))):
            raise ValueError("Ungültige Meldeart")
        return state

    def _save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)

    def preference(self, action="status", geo=False):
        if type(geo) is not bool:
            raise ValueError("Ungültige Ortsfreigabe")
        with self.lock:
            state = self._load()
            show = False
            if action == "claim" and not state:
                # Bereits vor dem Anzeigen ablegen. Auch ein zweiter Browser,
                # Schließen oder ein Neustart dürfen die Frage nicht wiederholen.
                state = {"enabled": False, "pending": True}
                self._save(state)
                show = True
            elif action in ("yes", "no", "once", "on", "off", "single"):
                if action in ("yes", "no", "once") and not state.get("pending"):
                    raise ValueError("Frage bereits erledigt")
                state.pop("pending", None)
                # enabled bleibt die alte Tagesfreigabe. Auch ein Downgrade
                # darf aus einem einzelnen Ping keine Tagesmeldung machen.
                state["enabled"] = action in ("yes", "on")
                state["once"] = action in ("once", "single")
                state["geo"] = geo and (state["enabled"] or state["once"])
                self._save(state)
                self.wake.set()
            elif action not in ("status", "claim"):
                raise ValueError("Unbekannte Auswahl")
            return {"show": show, "enabled": state.get("enabled", False),
                    "once": state.get("once", False), "geo": state.get("geo", False),
                    "attempted": "attempt" in state}

    def tick(self):
        with self.lock:
            state = self._load()
            day = utc_day()
            once = state.get("once", False)
            if once:
                # Ein früherer Tagesping zählt mit, selbst nach Aus- und Einschalten.
                if "attempt" in state:
                    return
            elif not state.get("enabled") or state.get("attempt", 0) >= day:
                return
            last = state.get("last")
            # Selbst bei Verbindungsabbruch nicht erneut senden. Der Empfänger
            # könnte schon gezählt haben. Eine Installations-ID entfällt so.
            state["attempt"] = day
            self._save(state)
            payload = {"mode": "once" if once else "daily", "geo": state.get("geo", False),
                       "version": self.version, "gap": min(30, day-last) if last else 0,
                       "long": day-state.get("first", day) >= 90}
            if send(payload):
                state.setdefault("first", day)
                state["last"] = day
                self._save(state)
            elif once:
                log.warning("Einmaliger Ping nicht angenommen. Kein weiterer Versuch.")
            else:
                log.warning("Tagesmeldung nicht angenommen. Neuer Versuch morgen.")

    def _loop(self):
        while True:
            self.wake.clear()
            try:
                self.tick()
            except Exception:
                log.warning("Freiwillige Meldung nicht möglich.", exc_info=True)
            self.wake.wait(300)

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="tagesmeldung").start()
