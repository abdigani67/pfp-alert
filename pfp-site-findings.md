# Places for People rental site: how the listings work

Checked 2026-12-13.

## Where the listings live

- Search site: `https://rent.placesforpeople.co.uk/` (the main site links here for England and Wales; Scotland has its own page at `placesforpeople.co.uk/find-a-home/homes-to-rent/scotland/`).
- It's an old-style ASP.NET site (`.aspx` pages, jQuery). The HTML is built on the server. **There is no JSON API**, and none is needed.
- **A plain HTTP GET returns the full results.** No browser, JavaScript, login or cookies are needed. Tested with `curl`.
- robots.txt only blocks `/secure/`, so the search and property pages may be crawled.

## Search URL

```
https://rent.placesforpeople.co.uk/properties.aspx
  ?loc=Manchester   location label (display only)
  &lat=53.4808      latitude   - REQUIRED, blank gives no results
  &lon=-2.2426      longitude  - REQUIRED
  &mil=30           radius: 5 | 10 | 30 | 50
  &max=9999         max rent per month: 400 | 500 | 600 | 9999 (no max)
  &bed=1            min bedrooms: 1-4
  &typ=0            0 all | 1 house | 2 flat | 3 bungalow | 4 garage
  &pag=1            page number (5 results per page)
```

The page uses Google Places to turn the typed town into lat/lon, so our script needs fixed coordinates for each area you care about. The form also has "over 55s" and "include under offer and let" options. Their URL parameter names haven't been captured yet; we'd get them by ticking the options once.

Note: a 30-mile Manchester search also returned Sheffield and Bradford, so the radius is loose. We should filter on our side as well.

## Each listing in the results HTML

Each listing is a `<div class="row repeater-div">` block containing hidden inputs:

| Field (input name ends with) | Example |
|---|---|
| `hidPropRef` | `03666005` - **stable unique ID** |
| `hidIntroHead` | `Two Bedroom, Mid-Terrace House, Wainman Street, Halifax, HX1 4RY` |
| `hidStatus` | `Live Advert` |
| `hidPropType` | `House` / `Flat` / `Bungalow` |
| `hidArchived` | `0` |

The visible text in the same block gives the rent (`£470 per month (£109 per week)`) and features (pets allowed, parking, etc.).
Detail page: `https://rent.placesforpeople.co.uk/property.aspx?i=<ID>`. Bedrooms only appear in the title and description text, as in "Two Bedroom". The detail page also gives the council tax band.

Paging links (`pag=2`, `pag=3`, ...) are in the HTML, so we loop until a page has no `repeater-div` blocks.

Some listings show a banner: "A high number of applications have already been received". That's another reason to be alerted quickly.

## The site already has email alerts

The results page says "We'll send email alerts when new properties become available" with a **Save this** button. It needs an account. It's worth turning on as a backup, but we don't know how often it sends. Our own checker can run every few minutes and push to your phone.

## What this means for our notifier

This is the easy case:

1. GET the search URL for each area (and each page).
2. Parse the `repeater-div` blocks and read the hidden inputs and the rent.
3. Compare `hidPropRef` against the IDs we've already seen; new ID = new listing.
4. Filter (area, rent, bedrooms, type, over-55s), then alert.
5. Run every 5-15 minutes. Polite: a few requests per run, normal user agent.

Python with `requests` and `BeautifulSoup` (or just regex) is enough, with no headless browser. The checker can run on Windows Task Scheduler or for free on a GitHub Actions schedule.
