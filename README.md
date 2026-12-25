# LAAX Home Dashboard

A wall dashboard for the TV in Laax: mountain webcams, weather, open lifts and
your house climate (heating, temperature, humidity, CO2). It is a plain static
page, so it runs on GitHub Pages and opens in the TV browser.

## What updates by itself

- **Clock, weather, webcams:** live in the browser, no setup. Weather is from
  Open-Meteo, webcams are the official Roundshot cameras used by live.laax.com.
- **Lifts, snow, house climate:** read from `data.json`. A small job refreshes
  that file (see Part 2 and Part 3). Until you set that up, the house tiles show
  "keine Verbindung" and the lift numbers show the seeded snapshot. Nothing is
  invented.

## Part 1: Put it on GitHub Pages

1. Create a repository, for example `laax-dashboard`, and upload every file here
   (keep the folder layout, including `.github/` and `scripts/`).
2. In the repo: **Settings > Pages**, set **Source = Deploy from a branch**,
   branch `main`, folder `/root`.
3. Open the page it gives you, for example
   `https://martindober.github.io/laax-dashboard/`.
4. On the TV: open the browser, go to that address. For a cleaner wall display,
   add it to the TV browser favourites or set it as the start page.

That already gives you webcams and weather. Parts 2 and 3 make the rest live.

## Part 2: Lifts and snow (no credentials)

1. In the repo: **Settings > Actions > General**, allow workflows to run and give
   them **read and write** permission.
2. Open the **Actions** tab, pick **Update dashboard data**, run it once.
   From then on it runs every 15 minutes, scrapes the open-lift and snow numbers
   from laax.com and commits `data.json`.

If laax.com changes its page and the scrape stops matching, the old numbers are
kept rather than showing something wrong. Tell me and I will adjust the parser.

## Part 3: House climate from Netatmo

Your temperature, humidity and CO2 come from a Netatmo station (CO2 is the giveaway,
only Netatmo measures it among the usual home brands). This needs a few one-time
credentials. I never handle these, you enter them yourself.

1. Go to `dev.netatmo.com`, sign in, **Create an app**. Note the **client ID**
   and **client secret**.
2. On that app page use the **token generator**. Tick scope `read_station`
   (and `read_thermostat` if you want heating state). Generate, and copy the
   **refresh token**.
3. In the GitHub repo: **Settings > Secrets and variables > Actions**, add:
   - `NETATMO_CLIENT_ID`
   - `NETATMO_CLIENT_SECRET`
   - `NETATMO_REFRESH_TOKEN`
   - optional `NETATMO_MODULE_NAME` (the indoor module to read, if you have more than one)
   - optional `NETATMO_HOME_ID` (turns on heating state via the Energy API)
4. Netatmo rotates the refresh token on each use. So the job can keep working,
   add one more secret `GH_PAT`: a fine grained personal access token limited to
   this repo with **Secrets: read and write**. The workflow uses it to store the
   new refresh token after each run. Skip this only if you refresh by hand.

Once the secrets are in, the next run fills the house tiles with live readings.

### If your heating is Tado, not Netatmo

Netatmo covers temperature, humidity and CO2. If the heating itself is Tado or
another system, tell me and I will add a second fetcher for the heating tile. The
climate values stay on Netatmo either way.

## Alternative: run it on your Synology NAS

If you would rather not use GitHub Actions for the Netatmo part, the NAS can run
`scripts/update_data.py` on a cron every 15 minutes and `git push` the updated
`data.json`. The NAS keeps the rotating refresh token privately in
`scripts/token.json`, so no `GH_PAT` is needed. Ask me and I will write the exact
cron and the token file.

## Tweaks

- **Cameras:** edit the `CAMS` list in `app.js` (the `id` is the Roundshot cam
  number). Current set: Crap Sogn Gion Park 44, Plaun 45, Vorab 49, Crap Masegn 46.
- **Weather location:** edit `VALLEY` and `MOUNTAIN` in `app.js`.
- **CO2 and humidity colours:** thresholds are in `app.js` (`co2Class`, `humClass`).

## Files

```
index.html                     the dashboard
styles.css                     layout, 1920x1080 wall display
app.js                         clock, weather, webcams, reads data.json
data.json                      lift/snow/house values (refreshed by the job)
scripts/update_data.py         the refresher (laax.com + Netatmo)
.github/workflows/update-data.yml   runs it every 15 minutes
```
