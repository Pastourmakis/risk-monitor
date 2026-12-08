# Country risk monitor

A dashboard you run on your own Windows PC. It opens as a page in your browser and needs no Claude account to run. Italy is the first country, and the folder is laid out so more countries can be added.

## What updates, and from where

| Part of the page | Where it comes from | How it gets to the PC |
|---|---|---|
| 10-year yields and spreads (monthly), fiscal balances, debt, GDP, inflation, unemployment, sentiment | Eurostat API | Downloaded by `update.py` on this PC |
| Daily 10-year BTP yield since November 2023 | Banca d'Italia statistical database, table BMK0200 (benchmark BTP gross yields, released once a month) | Downloaded by `update.py` on this PC |
| Daily 10-year Bund yield since November 2023 | Deutsche Bundesbank API (10-year par yield on Federal securities, daily) | Downloaded by `update.py` on this PC |
| Daily FTSE MIB close since November 2023 | Borsa Italiana index data (the service behind its index charts) | Downloaded by `update.py` on this PC |
| Who holds the bonds | ECB quarterly sector accounts | Downloaded by `update.py` on this PC |
| BTP, OAT and Bono 10-year spreads over the Bund, daily | Borsa Italiana's spread pages (data by Teleborsa), about five years of daily closes | Downloaded by `update.py` |
| Nominal GDP in US dollars, Italy and peers | IMF World Economic Outlook (DataMapper API, indicator NGDPD), updated by the IMF in April and October | Downloaded by `update.py` on this PC |
| Narrative, news, calendar, daily closes, CDS, forecasts | Written by Claude each weekday at 06:45 Warsaw time | Downloaded from your content folder (see step 5) |
| Monthly poll averages and the latest average by list (for the seat projection) | National polls listed on the English Wikipedia article on opinion polling for the next Italian general election, read through Wikipedia's API | Computed by `update.py` |
| Parliament seats, party profiles, government | Checked by Claude on the first weekday of each month, changed only when something has changed | Downloaded from your content folder (see step 5) |

The daily spread and yield charts draw one line per measure. It uses official data up to the last day released and the press closes from the content folder after it, from a dashed vertical line. Each Banca d'Italia release replaces the press closes for those days, so the dashed line moves forward.

If any download fails, the page uses the last good copy, then the copy shipped in this folder. The "Sources and data dates" section at the bottom of the page shows which copy each part used and how recent it is.

## Setup

1. Install Python 3.9 or later from https://www.python.org/downloads/ and tick **Add python.exe to PATH**. Nothing else needs installing.
2. Unzip this folder somewhere permanent, for example `Documents\risk-monitor`.
3. Double-click `setup.pyw`. The launchers are Python files because Windows Smart App Control blocks unsigned .bat and PowerShell scripts, while Python and Windows' own task scheduler are signed and allowed. It builds the page, opens it, and creates a Windows scheduled task that refreshes it on weekdays at 07:30 and 13:00. If the PC is off at those times, the task catches up when it next starts.
4. Open the dashboard any time with `open_dashboard.pyw`, or bookmark `output\Italy_Risk_Monitor.html`.
5. Connect the daily narrative (once). Claude's morning task writes its files to a private GitHub repository, and the PC downloads them from there.
   1. Create a free account at https://github.com and a **private** repository, for example `risk-monitor-content`. It can be empty.
   2. In the Claude app, connect GitHub (Settings, then Connectors) and tell Claude the repository's name. Claude then adds the files and updates its morning task to write there.
   3. On GitHub, create a fine-grained personal access token (Settings, then Developer settings, then Personal access tokens). Give it access to that one repository only, with **Contents: Read-only** permission.
   4. Open `config.json` in Notepad and fill in two lines, replacing OWNER and REPO with your GitHub user name and the repository name:

      ```
      "content_url": "https://api.github.com/repos/OWNER/REPO/contents/{country}/",
      "github_token": "github_pat_...",
      ```

   Until this step is done, the page still updates its official data every day, and the narrative and news stay at the copy shipped in this folder.

## Running by hand

Double-click `update_now.pyw` to refresh now, or run `python update.py --open` from this folder. `python update.py --offline` rebuilds the page from saved copies without going online.

## If something looks wrong

Each run appends to `output\update.log`. The PC needs to reach `ec.europa.eu`, `data-api.ecb.europa.eu`, `infostat.bancaditalia.it`, `api.statistiken.bundesbank.de`, `charts.borsaitaliana.it`, `www.imf.org` and `api.github.com`. Behind a corporate proxy, set the `HTTPS_PROXY` environment variable to the proxy address. Python on Windows uses the Windows certificate store, so company certificates normally work.

The tests run offline with `python -m unittest discover -s tests`.

## Folder layout

- `update.py` downloads data and builds the pages.
- `config.json` holds the content folder address, the token and the list of countries.
- `countries\italy\` holds the page design (`page.html`, `app.js`), the country settings (`country.json`) and the shipped copies of the data (`data\`, `content\`). The tab background pictures are in `img\`. Replace a file with another picture of the same name to change one. To show leader photos and party logos on the Politics tab, save them as `img\people\<id>.jpg` and `img\logos\<id>.png` (also .jpeg, .png or .webp), where id is fdi, pd, m5s, fi, lega, fn, avs, az, iv, pe, nm or scn. The Prime Minister card uses the photo of the Prime Minister's party leader. Without a file the page shows initials and the party colour. The seat projection is computed on the page from the latest poll average under the Stabilicum rules in `electoral_rules.json`.
- `sources\` holds the request template for the Banca d'Italia database. The first run reads about 37 pages of 30 days each; later runs read only the last 3.
- `web\` holds the chart library (d3, BSD licence), the theme and the small runtime that lets the page run outside Claude.
- `cache\` keeps the last good downloads. `output\` holds the built page and the log.

To add a country, ask Claude to create `countries\<name>\` from the Italy folder with that country's series, page text and content, then add the name to `countries` in `config.json`.
