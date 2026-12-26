#!/usr/bin/env python3
"""Refreshes data.json for the LAAX dashboard.

Only the house climate lives here now. Temperature, humidity and CO2 come from a
Netatmo Healthy Home Coach, which needs a private token, so it runs in the
GitHub Action rather than in the browser. Lifts and webcams are fetched live by
the dashboard itself from public APIs, so they are not handled here.

Credentials come from environment variables (GitHub Actions secrets) or, when
run on your own machine, from a local token.json that this script keeps up to
date (Netatmo rotates the refresh token on each use).

Required (token must have the read_homecoach scope):
  NETATMO_CLIENT_ID, NETATMO_CLIENT_SECRET, NETATMO_REFRESH_TOKEN
Optional:
  NETATMO_MODULE_NAME   name of the Home Coach to read (else the first one)

Nothing here prints secrets. If a step fails, the previous values are kept so
the dashboard never shows invented numbers.
"""
import json
import os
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
    try:
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump({"refresh_token": out.get("refresh_token", refresh)}, f)
    except Exception:
        pass
    return out.get("access_token")


def netatmo_house(token):
    """Temperature, humidity and CO2 from the Netatmo Healthy Home Coach."""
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


# ------------------------------------------------------------------------ main
def main():
    data = {"house": {"temp_c": None, "humidity": None, "co2_ppm": None}}

    try:
        token = netatmo_token()
        if token:
            temp, hum, co2 = netatmo_house(token)
            data["house"]["temp_c"] = temp
            data["house"]["humidity"] = hum
            data["house"]["co2_ppm"] = co2
        else:
            print("Netatmo credentials not set, house values left empty.", file=sys.stderr)
    except Exception as e:
        print("Netatmo step skipped:", e, file=sys.stderr)

    data["updated"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    data["source"] = "Netatmo Home Coach"
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("data.json updated at", data["updated"])


if __name__ == "__main__":
    main()
