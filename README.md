# Places for People new-home alert

Checks [rent.placesforpeople.co.uk](https://rent.placesforpeople.co.uk) on GitHub Actions (free; scheduled every 5 minutes, but GitHub often runs it only a few times a day)
and sends a push notification to your phone for every new home in your area.

Search used (same as the saved search on the site):
10 miles · all types · no max rent · 1+ bedrooms · exclude over-55s · include under offer and let.
Change these in `.github/workflows/check.yml`.

## How it works

1. One search request per run. Page 1 of the results contains the map coordinates of every match.
2. Homes further than `RADIUS_MILES` from your point are ignored (the site's own radius is loose).
3. For each home not in `seen.json`, it opens the listing, reads the title and rent, and sends a notification
   with a button that opens the listing.
4. `seen.json` is saved back to the repo so you're only told once per home.

The site limits how many searches one connection can make in a short time ("Search Limit Reached").
One search every 5 minutes is well under that. If a run is blocked, nothing is marked as seen,
and you get a warning after two blocked runs in a row. The site may also refuse GitHub's servers outright (HTTP 403).

## Setup

1. **Phone:** install the free **ntfy** app (App Store / Play Store), tap **+** and subscribe to your topic
   (the name in the `NTFY_TOPIC` secret). Anyone who knows the topic name can read it, so keep it private.
2. **GitHub:** create a **public** repository (public repos get unlimited free Actions minutes;
   a private repo's 2,000 free minutes/month only cover a check about every 30 minutes) and push this folder.
   The code contains no personal details; your location and topic live in secrets.
3. In the repo: **Settings → Secrets and variables → Actions → New repository secret**, add:
   - `HOME_LAT`, the latitude of your search centre
   - `HOME_LON`, the longitude
   - `NTFY_TOPIC`, your topic name
4. **Actions** tab → enable workflows → *Check Places for People* → **Run workflow** to test.
   The first successful run sends "Places for People alert is running".

## Run locally

```powershell
$env:HOME_LAT="51.489"; $env:HOME_LON="-2.646"; $env:NTFY_TOPIC="your-topic"; $env:DRY_RUN="1"; python pfp_alert.py
```
