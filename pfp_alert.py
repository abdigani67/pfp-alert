"""Places for People new-listing alert.

Checks rent.placesforpeople.co.uk for homes near you and sends a phone push
notification (via ntfy.sh) for each listing it hasn't seen before.

Settings come from environment variables (GitHub Actions secrets):
  HOME_LAT, HOME_LON   centre of the search (keep these secret)
  NTFY_TOPIC           your private ntfy topic name (keep secret)
Optional:
  RADIUS_MILES         default 10
  MIN_BEDROOMS         default 1
  MAX_RENT             default 9999 (no maximum)
  PROPERTY_TYPE        0 all, 1 house, 2 flat, 3 bungalow, 4 garage (default 0)
  OVER_55S             0 include, 1 only, 2 exclude (default 2)
  INCLUDE_LET          1 to include "under offer" and "let" listings (default 1)
  DRY_RUN              1 to print instead of sending notifications
"""

import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://rent.placesforpeople.co.uk"
STATE_FILE = Path(__file__).with_name("seen.json")
UA = "Mozilla/5.0 (personal new-listing alert; checks every 5 minutes)"


def env(name, default=None, required=False):
    value = os.environ.get(name, "").strip()
    if not value:
        if required:
            sys.exit(f"Missing setting: {name}")
        return default
    return value


HOME_LAT = float(env("HOME_LAT", required=True))
HOME_LON = float(env("HOME_LON", required=True))
NTFY_TOPIC = env("NTFY_TOPIC", required=True)
RADIUS = float(env("RADIUS_MILES", "10"))
MIN_BEDS = int(env("MIN_BEDROOMS", "1"))
MAX_RENT = int(env("MAX_RENT", "9999"))
PROP_TYPE = env("PROPERTY_TYPE", "0")
OVER_55S = env("OVER_55S", "2")
INCLUDE_LET = env("INCLUDE_LET", "1") == "1"
DRY_RUN = env("DRY_RUN", "0") == "1"
BLOCKED_WARN_AT = 2  # warn the phone once, after this many refusals in a row


class Blocked(Exception):
    """The site refused us: 'Search Limit Reached' page, or HTTP 403/429."""


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                final_url = resp.geturl()
                text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):  # a refusal, not a blip: don't hammer it
                raise Blocked(f"HTTP {exc.code}") from exc
            if attempt == 2:
                raise
            print(f"Fetch failed ({exc}), retrying...")
            time.sleep(5)
            continue
        except Exception as exc:  # network blips: retry a couple of times
            if attempt == 2:
                raise
            print(f"Fetch failed ({exc}), retrying...")
            time.sleep(5)
            continue
        if "badip" in final_url or "botsearch" in final_url or "Search Limit Reached" in text:
            raise Blocked(final_url)
        return text


def miles(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def search_url(page=1):
    # The site's own radius filter is loose, so ask for a wider area and
    # filter by real distance ourselves.
    site_radius = 30 if RADIUS <= 30 else 50
    params = {
        "loc": "Search",
        "lat": f"{HOME_LAT:.4f}",
        "lon": f"{HOME_LON:.4f}",
        "mil": site_radius,
        "max": MAX_RENT,
        "bed": MIN_BEDS,
        "typ": PROP_TYPE,
        "overfifty": OVER_55S,
        "incunderoffer": "1" if INCLUDE_LET else "",
        "pag": page,
    }
    return f"{BASE}/properties.aspx?{urllib.parse.urlencode(params)}"


def find_listings():
    """Return {id: {lat, lon, type}} for every result in the search.

    Page 1 contains a map array (arrLatLng) with the coordinates of all
    results across all pages, so one request is enough.
    """
    page = fetch(search_url(1))
    found = {}
    for lat, lon, ref, ptype in re.findall(
        r"\[\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*,\s*'(\d+)'\s*,\s*'([^']*)'", page
    ):
        found[ref] = {"lat": float(lat), "lon": float(lon), "type": ptype}
    # Fallback: listings without coordinates still have a hidden reference.
    for ref in re.findall(r'hidPropRef" value="(\d+)"', page):
        found.setdefault(ref, {"lat": None, "lon": None, "type": ""})
    return found


def listing_details(ref):
    url = f"{BASE}/property.aspx?i={ref}"
    page = fetch(url)
    title = re.search(r'<p class="h4">\s*([\s\S]*?)\s*</p>', page)
    rent = re.search(r'<p class="h5">\s*([\s\S]*?per month[\s\S]*?)\s*</p>', page)
    # The banner is always in the page; it's hidden inside a 'displaynone' div
    # unless the listing really has lots of applications.
    hidden_banner = re.search(
        r"displaynone['\"]>\s*(?:<div[^>]*>\s*){2}<h4[^>]*>\s*A high number of applications", page)
    busy = "A high number of applications" in page and not hidden_banner
    clean = lambda m: html.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    title_text = clean(title)
    beds = re.search(r"\b(one|two|three|four|five|\d)[\s-]*bed", title_text, re.I)
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    beds_n = None
    if beds:
        b = beds.group(1).lower()
        beds_n = int(b) if b.isdigit() else words[b]
    return {"url": url, "title": title_text or f"Property {ref}", "rent": clean(rent),
            "beds": beds_n, "busy": busy}


def notify(title, message, click_url=None, tags="house"):
    if DRY_RUN:
        print(f"[DRY RUN] {title}\n{message}\n{click_url or ''}\n")
        return
    headers = {"Title": title.encode("utf-8"), "Tags": tags, "Priority": "high"}
    if click_url:
        headers["Click"] = click_url
        headers["Actions"] = f"view, Open listing, {click_url}"
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}", data=message.encode("utf-8"),
        headers=headers, method="POST")
    urllib.request.urlopen(req, timeout=30).read()


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"seen": {}, "last_checked": None}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def main():
    state = load_state()
    try:
        run(state)
        state["blocked_runs"] = 0
    except Blocked as exc:
        # Don't treat the block page as "no homes"; nothing is marked seen,
        # so anything new is picked up on the next successful run.
        state["blocked_runs"] = state.get("blocked_runs", 0) + 1
        print(f"Site is rate-limiting this run ({exc}). Blocked runs in a row: {state['blocked_runs']}")
        if state["blocked_runs"] == BLOCKED_WARN_AT:
            notify("Places for People alert is blocked",
                   f"The site has refused the last {BLOCKED_WARN_AT} checks, so you won't get "
                   "new-home alerts right now. Check the site yourself meanwhile.",
                   BASE, tags="warning")
    save_state(state)


def run(state):
    first_run = not state["seen"] and state["last_checked"] is None
    listings = find_listings()
    print(f"Site returned {len(listings)} listings")

    new_alerts = 0
    for ref, info in listings.items():
        if ref in state["seen"]:
            continue
        dist = None
        if info["lat"] is not None:
            dist = miles(HOME_LAT, HOME_LON, info["lat"], info["lon"])
            if dist > RADIUS:
                continue  # outside your area: ignore, but re-check later in case it moves
        details = listing_details(ref)
        if OVER_55S == "2" and re.search(r"over\s*55", details["title"], re.I):
            state["seen"][ref] = {"skipped": "over 55s"}
            continue
        if details["beds"] is not None and details["beds"] < MIN_BEDS:
            state["seen"][ref] = {"skipped": "too few bedrooms"}
            continue

        state["seen"][ref] = {
            "title": details["title"], "rent": details["rent"],
            "first_seen": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        }
        lines = [details["title"]]
        if details["rent"]:
            lines.append(details["rent"])
        if dist is not None:
            lines.append(f"{dist:.1f} miles away · {info['type'] or 'home'}")
        if details["busy"]:
            lines.append("Lots of applications already - apply fast")
        notify("New Places for People home", "\n".join(lines), details["url"])
        new_alerts += 1
        print(f"Alerted: {ref} {details['title']}")

    if first_run:
        notify("Places for People alert is running",
               f"Watching homes within {RADIUS:g} miles. "
               f"{new_alerts} matching home(s) listed right now.", tags="white_check_mark")

    state["last_checked"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"Done. {new_alerts} new alert(s).")


if __name__ == "__main__":
    main()
