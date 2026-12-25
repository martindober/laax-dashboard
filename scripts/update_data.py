#!/usr/bin/env python3
"""Refreshes data.json for the LAAX dashboard.

Pulls:
  - House climate (temperature, humidity, CO2) from a Netatmo station module.
  - Optional heating state from Netatmo Energy (if NETATMO_HOME_ID is set).
  - Best-effort open-lifts / snow numbers scraped from laax.com.

Credentials come from environment variables (GitHub Actions secrets) or, when
run on your own machine such as the Synology NAS, from a local token.json that
this script keeps up to date (Netatmo rotates the refresh token on each use).

Required for the house data:
  NETATMO_CLIENT_ID, NETATMO_CLIENT_SECRET, NETATMO_REFRESH_TOKEN
Optional:
  NETATMO_MODULE_NAME   name of the indoor module to read (else first indoor)
  NETATMO_HOME_ID       enables heating state via the Energy API

Nothing here prints secrets. If a step fails, the previous value is kept so the
dashboard never shows invented numbers.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data.json")
TOKEN_FILE = os.path.join(HERE, "token.json")  # used when running outside Actions


def http(url, data=None, headers=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


# --------------------------------------------------------------------- Netatmo
def netatmo_token():
    """Return a fresh access token, rotating and persisting the refresh token."""
    cid = os.environ.get("NETATMO_CLIENT_ID")
    secret = os.environ.get("NETATMO_CLIENT_SECRET")
    refresh = os.environ.get("NETATMO_REFRESH_TOKEN")
    # Local run: prefer a rotated token stored next to the script.
    stored = load_json(TOKEN_FILE, {})
    refresh = stored.get("refresh_token") or refresh
    if not (cid and secret and refresh):
        return None
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "client_id": cid,
        "client_secret": secret,
    }).encode()
    out = json.loads(http("https://api.netatmo.com/oauth2/token", data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"}))
    # Persist the rotated refresh token for the next local run.
    try:
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump({"refresh_token": out.get("refresh_token", refresh)}, f)
    except Exception:
        pass
    return out.get("access_token")


def netatmo_house(token):
    """Read temperature, humidity and CO2 from the chosen indoor module."""
    want = os.environ.get("NETATMO_MODULE_NAME")
    raw = http("https://api.netatmo.com/api/getstationsdata",
               headers={"Authorization": "Bearer " + token})
    body = json.loads(raw).get("body", {})
    devices = body.get("devices", [])
    temp = hum = co2 = None
    for dev in devices:
        # The main indoor unit measures CO2 directly.
        candidates = [dev] + dev.get("modules", [])
        for mod in candidates:
            dd = mod.get("dashboard_data") or {}
            name = mod.get("module_name") or mod.get("station_name") or ""
            has_climate = "CO2" in dd or "Temperature" in dd
            if not has_climate:
                continue
            if want and want.lower() not in name.lower():
                continue
            temp = dd.get("Temperature", temp)
            hum = dd.get("Humidity", hum)
            co2 = dd.get("CO2", co2)
            if want:
                return temp, hum, co2
    return temp, hum, co2


def netatmo_heating(token):
    """Optional: heating state from the Netatmo Energy (thermostat) API."""
    home_id = os.environ.get("NETATMO_HOME_ID")
    if not home_id:
        return None
    raw = http("https://api.netatmo.com/api/homestatus?home_id=" +
               urllib.parse.quote(home_id),
               headers={"Authorization": "Bearer " + token})
    home = json.loads(raw).get("body", {}).get("home", {})
    on = None
    target = None
    for mod in home.get("modules", []):
        if "boiler_status" in mod:
            on = bool(mod.get("boiler_status"))
    for room in home.get("rooms", []):
        if room.get("therm_setpoint_temperature") is not None:
            target = room.get("therm_setpoint_temperature")
            break
    if on is None:
        return None
    return {"on": on, "state": "Ein" if on else "Aus", "target": target}


# ------------------------------------------------------------------- lift data
def laax_lifts():
    """Best-effort scrape of the public opening-hours page. Returns {} on any miss."""
    try:
        html = http("https://www.laax.com/de/opening-hours",
                    headers={"User-Agent": "Mozilla/5.0 LaaxDashboard"})
    except Exception:
        return {}
    out = {}
    m = re.search(r"Bergbahnen\s*(\d+)\s*offen\s*(\d+)\s*geschlossen", html)
    if m:
        opened, closed = int(m.group(1)), int(m.group(2))
        out["lifts"] = {"open": opened, "total": opened + closed,
                        "note": "geschlossen" if opened == 0 else "in Betrieb"}
    return out


# ------------------------------------------------------------------------ main
def main():
    data = load_json(DATA, {})
    data.setdefault("house", {"heating": {}, "temp_c": None, "humidity": None, "co2_ppm": None})

    # Mountain operations (keep old numbers if the scrape misses).
    try:
        lifts = laax_lifts()
        if "lifts" in lifts:
            data["lifts"] = lifts["lifts"]
    except Exception as e:
        print("lift scrape skipped:", e, file=sys.stderr)

    # House climate.
    try:
        token = netatmo_token()
        if token:
            temp, hum, co2 = netatmo_house(token)
            data["house"]["temp_c"] = temp
            data["house"]["humidity"] = hum
            data["house"]["co2_ppm"] = co2
            heat = netatmo_heating(token)
            if heat is not None:
                data["house"]["heating"] = heat
        else:
            print("Netatmo credentials not set, house values left unchanged.", file=sys.stderr)
    except Exception as e:
        print("Netatmo step skipped:", e, file=sys.stderr)

    data["updated"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    data["source"] = "laax.com + Netatmo"
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("data.json updated at", data["updated"])


if __name__ == "__main__":
    main()
