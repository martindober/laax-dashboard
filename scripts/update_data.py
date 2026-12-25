#!/usr/bin/env python3
"""Refreshes data.json for the LAAX dashboard.

Pulls:
  - House climate (temperature, humidity, CO2) from a Netatmo Healthy Home Coach.
  - Best-effort open-lifts / snow numbers scraped from laax.com.

Credentials come from environment variables (GitHub Actions secrets) or, when
run on your own machine such as the Synology NAS, from a local token.json that
this script keeps up to date (Netatmo rotates the refresh token on each use).

Required for the house data (token must have the read_homecoach scope):
  NETATMO_CLIENT_ID, NETATMO_CLIENT_SECRET, NETATMO_REFRESH_TOKEN
Optional:
  NETATMO_MODULE_NAME   name of the Home Coach to read (else the first one)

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
    """Read temperature, humidity and CO2 from the Netatmo Healthy Home Coach.

    The Home Coach uses its own endpoint (gethomecoachsdata) and the
    read_homecoach scope, separate from the weather station.
    """
    want = os.environ.get("NETATMO_MODULE_NAME")
    raw = http("https://api.netatmo.com/api/gethomecoachsdata",
               headers={"Authorization": "Bearer " + token})
    devices = json.loads(raw).get("body", {}).get("devices", [])
    for dev in devices:
        name = dev.get("station_name") or dev.get("name") or dev.get("module_name") or ""
        if want and want.lower() not in name.lower():
            continue
        dd = dev.get("dashboard_data") or {}
        if "Temperature" in dd or "CO2" in dd:
            return dd.get("Temperature"), dd.get("Humidity"), dd.get("CO2")
    return None, None, None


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


# ------------------------------------------------------------- gatecam frame
# The Laax Murschetg - Larnags gatecam (GB12, the gondola toward Curnius). Its
# frame image lives on cdn.xplores.net under a per-frame hash, so there is no
# stable URL. We read the detail page and take the current frame's hash.
GATECAM_ID = "5989fa50-d47f-4d6c-88e6-382861e27de0"
GATECAM_NAME = "Laax Murschetg (Larnags)"
GATECAM_ALT = "1100 m"


def gatecam_frame():
    """Resolve the current gatecam frame URL. Returns None on any miss."""
    try:
        html = http("https://www.laax.com/en/webcams/" + GATECAM_ID,
                    headers={"User-Agent": "Mozilla/5.0 LaaxDashboard"})
    except Exception:
        return None
    m = re.search(r"webcam-frames/" + re.escape(GATECAM_ID) + r"/([0-9a-f]+)-", html)
    if not m:
        return None
    return ("https://cdn.xplores.net/webcam-frames/" + GATECAM_ID + "/" +
            m.group(1) + "-full.webp")


# ------------------------------------------------------------------------ main
def main():
    data = load_json(DATA, {})
    data["house"] = {"temp_c": None, "humidity": None, "co2_ppm": None}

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
        else:
            print("Netatmo credentials not set, house values left unchanged.", file=sys.stderr)
    except Exception as e:
        print("Netatmo step skipped:", e, file=sys.stderr)

    # Larnags gatecam frame (keep the old frame if the lookup misses).
    try:
        url = gatecam_frame()
        gate = data.get("gatecam") or {}
        gate["name"] = GATECAM_NAME
        gate["alt"] = GATECAM_ALT
        if url:
            gate["url"] = url
        data["gatecam"] = gate
    except Exception as e:
        print("gatecam lookup skipped:", e, file=sys.stderr)

    data["updated"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    data["source"] = "laax.com + Netatmo"
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("data.json updated at", data["updated"])


if __name__ == "__main__":
    main()
