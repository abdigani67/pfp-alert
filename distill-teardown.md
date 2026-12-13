# Distill Web Monitor — how it works (functional teardown)

Goal: understand Distill well enough to build our own notifier for Places for People listings.
This is based on how Distill behaves and what it documents publicly, not on decompiled code.

## 1. What Distill is

Three front ends share one engine and one account:

| Part | What it does | Where checks run |
|---|---|---|
| Browser extension (Chrome, Edge, Firefox) | Pick parts of a page, run checks, show alerts | In your browser, only while it is open |
| Desktop app (Electron) | Same engine, runs in the background | Your PC, only while it is on |
| Cloud monitors (distill.io) | Same monitors, run on Distill's servers | Their servers, 24/7, limited by plan |

All three sync monitors and change history through the distill.io account.

## 2. The data model

Everything is a **monitor**. Roughly:

```
Monitor {
  url
  type:        webpage-part | full-page | page-source | rss | json/xml | sitemap
  selector:    { frame, include: [CSS/XPath...], exclude: [CSS/XPath...] }
  render_mode: static fetch (plain HTTP)  |  real browser tab (runs JavaScript)
  macro:       optional steps before reading: open URL, click, type, wait, log in
  schedule:    interval (seconds to days), optional "only between hours / days"
  conditions:  optional rules: text contains / doesn't contain, number went up/down,
               value above/below, regex match, length changed
  actions:     popup, sound, email, SMS, push, webhook, Slack/Discord/Telegram, open tab
  state:       last snapshot, last check time, error count, history[]
}
```

## 3. The check loop (the core of the product)

Every time a monitor is due:

1. **Load** the page.
   - Static mode: a plain HTTP GET with browser cookies. Fast, but misses content drawn by JavaScript.
   - Tab mode: opens a hidden or background tab, waits for the page to load and settle, then reads the DOM. Needed for JavaScript-heavy sites such as React or Angular listing pages.
2. **Run the macro** if there is one (log in, accept cookies, click "Search", etc.).
3. **Extract**: apply the include selectors, remove the exclude selectors, then take the text (or the HTML/attributes for source mode).
4. **Normalise**: trim whitespace and drop noise such as dates and counters, so tiny changes don't trigger alerts.
5. **Compare** with the last snapshot (a hash first, then a diff if the hash changed).
6. **Evaluate conditions**: a change only counts if it passes the rules ("text contains 'Leeds'", "number increased").
7. **Fire actions** and store the new snapshot plus a highlighted diff in the history.
8. **Errors**: a failed load or a selector that matches nothing is counted. After repeated failures the user is told the monitor is broken, which usually means the site layout changed.

## 4. The visual selector

When you add a monitor, Distill injects a script into the page. As you hover, it outlines elements; clicking one records a CSS selector or XPath for it. You can add several includes and excludes. This is the main thing that makes it friendly for non-coders. In our own tool the equivalent is a CSS selector we choose once by inspecting the page.

## 5. Where it falls short for us

- Local checks stop when the browser or PC is off; cloud checks cost money for short intervals.
- It reports "something changed", not "a new property appeared". It doesn't understand listings, so a reordered list or a changed price looks the same as a new home.
- Filtering (area, bedrooms, rent) can only be done with text conditions, which are fragile.

## 6. What our version needs (the minimum)

1. A **fetcher**: plain HTTP first; a headless browser (Playwright) only if the Places for People search page needs JavaScript. Better still, call the JSON API the page itself uses, if it has one.
2. A **parser** that turns the page into a list of listings: `{id, title, area, bedrooms, rent, url}`.
3. **State**: a small file or database of listing IDs already seen.
4. **Diff by ID**: new ID means a new listing; unlike Distill, reordering and edits don't trigger alerts.
5. **Filters**: area, bedrooms, max rent, property type.
6. **Notifier**: email, Telegram, push (e.g. ntfy.sh) or SMS.
7. A **scheduler** that runs 24/7: Windows Task Scheduler, a GitHub Actions cron, or a small cloud function.

Next step: inspect the Places for People search pages to see whether the listings come from a JSON API (easy and reliable) or only from rendered HTML.
