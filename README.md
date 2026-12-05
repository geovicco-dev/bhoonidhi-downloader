# bhoonidhi-downloader

[![PyPI version](https://img.shields.io/pypi/v/bhoonidhi-downloader.svg?logo=python&logoColor=white&label=PyPI&style=flat)](https://pypi.org/project/bhoonidhi-downloader/)
[![Documentation](https://img.shields.io/badge/docs-MkDocs-blue.svg)](https://geovicco-dev.github.io/bhoonidhi-downloader/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![YouTube Video Demo](https://img.shields.io/badge/YouTube-Demo-red)](https://youtu.be/Y3naYuyr3NA)

CLI and Python SDK for [ISRO's Bhoonidhi Browse &amp; Order portal](https://bhoonidhi.nrsc.gov.in/) (NRSC) — programmatic **search and download of satellite imagery from Indian satellite missions** (ResourceSat, NISAR, CartoSat, EOS, and more) alongside international **Earth-observation / remote-sensing** data (Sentinel, Landsat). It reaches the portal's full archive of **41 satellite missions and 79 sensors** — see the [supported missions](docs/supported-missions.md).

Find scenes over an area and date range, keep your searches to come back to them later and refresh them to fetch new scenes for the time diff only. Scenes that need ordering or payment are staged to the Bhoonidhi cart to finish on the portal. Everything the `bhd` command does is also a method on the Python SDK, for scripting and pipelines.

## Features

- **Search by bounding box or point + radius** — filter by satellite, sensor, product and date range. `--sat` is required; `--sen` and `--prod` narrow it to one sensor or one product. Repeat `--sat` as `SAT[:SEN[:PROD]]` to search several missions at once.
- **Named, persistent queries** — every search is saved under a short slug (`misty-falcon`), so you can come back to it later, refresh it for new scenes, or download from it without re-querying the portal.
- **Concurrent, verified downloads** — fetches multiple scenes in parallel, verifies each with a SHA256, and skips anything already downloaded.
- **Cart staging** — stage scenes into the Bhoonidhi cart from a saved query — priced, on-order, open-but-archived, or direct-download — and finish the order in the Browse &amp; Order portal.
- **Browse the archive** — list every satellite/sensor Bhoonidhi currently supports, live from the portal.
- **Session management** — login once, refresh your token automatically while it's still within Bhoonidhi's refresh window; re-enter credentials only once that window has closed.
- **Scriptable** — every command has a matching method on `BhoonidhiClient`, so you can drive searches and downloads from a Python script or notebook for programmatically accessing the entire archive.

## Installation

```shell
pip install bhoonidhi-downloader
```

This installs two equivalent commands — `bhoonidhi-downloader` and the shorter `bhd`. They're the same tool; use whichever you'd rather type.

## Quickstart

Log in, run a search, and download what you find — three commands, start to finish:

```shell
# 1. Authenticate (prompts for username/password; waits for email OTP if the portal sends one)
bhd auth login

# 2. Search a bounding box + date range, save the results as a named query
bhd query create 2025-12-01 2025-12-30 --sat Sentinel-2A:MSI --minx 91.77 --maxx 92 --miny 25.496 --maxy 25.695

# 3. Download everything the query found
bhd query download misty-falcon --out ./downloads
```

`query create` prints the scenes it found in a table and tells you what slug it saved them under (here, `misty-falcon` — yours will be different). You don't have to download right away: come back anytime with `bhd query show misty-falcon`, or `bhd query refresh misty-falcon` to check for newly published scenes in the same area.

Prefer a point and radius over a bounding box? Swap `--minx`/`--maxx`/`--miny`/`--maxy` for `--lat`/`--lon`/`--radius` (radius defaults to 10km, 1-100km):

```shell
bhd query create 2025-12-01 2025-12-30 --sat Sentinel-2A:MSI --lat 25.58 --lon 91.89 --radius 15
```

`--sat` names the satellite and is the only required part. Narrow it with `--sen` and `--prod`; each level you add returns less:

```shell
# One product within a sensor (quote the sensor: the parentheses matter to the shell)
bhd query create 2025-12-01 2025-12-30 --sat EOS-06 --sen "OCM(GAC)" --prod L2C-Chlorophyll --minx 74 --maxx 80 --miny 12 --maxy 18

# A product whose portal name has no suffix, such as ResourceSat-2_AWIFS, is --prod Others
bhd query create 2025-12-01 2025-12-30 --sat ResourceSat-2 --sen AWIFS --prod Others --minx 91.77 --maxx 92 --miny 25.496 --maxy 25.695
```

To search several missions at once, repeat `--sat` and give each as `SAT[:SEN[:PROD]]`; `--sen` and `--prod` work with a single `--sat` only:

```shell
bhd query create 2025-12-01 2025-12-30 --sat ResourceSat-2A:LISS3 --sat CartoSat-3 --minx 91.77 --maxx 92 --miny 25.496 --maxy 25.695
```

An unknown satellite or sensor is skipped with a warning instead of failing the whole search; run `bhd archive list --sat X` first to see what's valid. A product that isn't in the saved product list makes bhd read the portal's list again. If the product is still missing, bhd searches it anyway and prints a warning, since the portal keeps serving some products it no longer lists.

bhd reads the product list from `~/.bhoonidhi/` and fetches it from the portal only on first use or with `bhd archive list --refresh`. When the saved copy is more than 7 days old, commands say so.

Every search is saved by default. For a one-off search — or a scripted/multi-worker run where you don't want query files piling up on disk — add `--no-save`: the scenes still print (and the SDK still returns them), but nothing is written under `~/.bhoonidhi/queries/` and no slug is generated:

```shell
bhd query create 2025-12-01 2025-12-30 --sat Sentinel-2A:MSI --minx 91.77 --maxx 92 --miny 25.496 --maxy 25.695 --no-save
```

## Command reference

Every command supports `--help` for its full option list. This is the short version; see the [API Reference](https://geovicco-dev.github.io/bhoonidhi-downloader/api/) for the underlying functions this calls into.

### `auth` — session management

| Command            | What it does                                                                                                                                         |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bhd auth login`   | Authenticate and save your session to `~/.bhoonidhi/session`. If the portal emails a 6-digit OTP, enter it when prompted (or pass `--otp`). |
| `bhd auth status`  | Show whether you're logged in and whether the token is still valid.                                                                                  |
| `bhd auth whoami`  | Print the current username.                                                                                                                          |
| `bhd auth refresh` | Get a fresh token without logging out and back in — only works if your session's still recent; once it's properly stale you'll need to log in again. |
| `bhd auth logout`  | Clear the saved session.                                                                                                                             |

### `archive` — browse what's available

| Command                                 | What it does                                                  |
| --------------------------------------- | ------------------------------------------------------------- |
| `bhd archive list`                      | List every satellite and sensor Bhoonidhi currently supports. |
| `bhd archive list --sat ResourceSat-2A` | Filter the list to one satellite — every sensor and product, plus the exact `--sat` value that selects each one, ready to paste into `query create`. |
| `bhd archive export --out archive.json` | Export the archive data to a file.                            |

### `query` — search, save, and download

| Command                                                                                                                      | What it does                                                                                                                                                                                                                                |
| ---------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bhd query create <dates> --sat SAT [--sen SEN] [--prod PROD]` with `--minx --maxx --miny --maxy` or `--lat --lon [--radius]` | Search and save the results as a new named query. For several missions, repeat `--sat` as `SAT[:SEN[:PROD]]`; give the area as a bounding box or a point + radius, not both. Add `--no-save` to run the search without writing a query file or generating a slug. Add `--slug NAME` to save it under a slug you choose.                                                                                        |
| `bhd query list`                                                                                                             | List all your saved queries.                                                                                                                                                                                                                |
| `bhd query show <slug>`                                                                                                      | Redisplay a saved query's scenes. `--filter ready\|archived\|onorder\|priced` narrows the table to one or more states.                                                                                                                         |
| `bhd query refresh <slug>`                                                                                                   | Check for new scenes matching an existing query.                                                                                                                                                                                            |
| `bhd query fork <slug>`                                                                                                      | Clone a query under a new name, without re-searching.                                                                                                                                                                                       |
| `bhd query download <slug> --out <dir>`                                                                                      | Download scenes from a saved query. Add `--select` to pick specific scenes, `--parallel` to control concurrency, `--force` to re-download, `--dry-run` to preview without fetching. Re-logs you in automatically if your session's expired. |
| `bhd query rename <slug>`                                                                                                    | Update a saved query's name/description.                                                                                                                                                                                                    |
| `bhd query rm <slug>`                                                                                                        | Delete a saved query.                                                                                                                                                                                                                       |

### `cart` — stage scenes to the Bhoonidhi cart

For scenes that `query download` can't fetch directly — priced, on-order, or open-but-archived — add them to the Bhoonidhi cart from a saved query, then finish the order in the Browse &amp; Order portal. Direct-download scenes can be downloaded with `query download` *or* staged to the cart; every access type routes automatically to the portal's direct-download, on-order, or priced cart based on its access type.

| Command               | What it does                                                                                                                                                                                                                   |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `bhd cart add <slug>` | Stage a saved query's scenes into the cart. Add `--select` to pick specific scenes; omit it to add the whole query.                                                                                                            |
| `bhd cart list`       | Show everything staged — all three carts in one table. `--last`/`--since`/`--until` widen the date window; `--filter ready\|archived\|onorder\|priced` narrows to one or more states (and only reads the carts that could match). |
| `bhd cart rm`         | Remove scenes — by cart row number (`--select 1,2`) or by a saved query's scenes (`<slug> --select 1`). Takes the same `--filter` as `cart list` to narrow which rows a number refers to.                                      |

## Calling it from Python

Every command shown above is also available from Python through the
`BhoonidhiClient` — same behaviour, no subprocess. This is the way to script
bulk ingestion or wire Bhoonidhi into a pipeline:

```python
from datetime import datetime

from bhoonidhi_downloader.sdk import BhoonidhiClient

client = BhoonidhiClient()
# otp_prompt is only called if the account needs a mailed OTP; a
# password-only account logs in without it being invoked.
client.login("my-username", "my-password", otp_prompt=lambda msg: input("OTP: "))

query = client.query.create(
    datetime(2025, 12, 1), datetime(2025, 12, 30),
    satellite="Sentinel-2A", sensor="MSI",
    minx=91.77, maxx=92.0, miny=25.496, maxy=25.695,
)

client.query.download(query.slug, "./downloads")
```

Already have the OTP in hand, or scripting a password-only account? Pass
`otp="123456"` instead of `otp_prompt` for non-interactive use.

Search several missions or narrow to one product with `selections` instead of `satellite`/`sensor`:

```python
from bhoonidhi_downloader.sdk import Selection

query = client.query.create(
    datetime(2025, 12, 1), datetime(2025, 12, 30),
    selections=[
        Selection(satellite="ResourceSat-2A", sensor="LISS3"),
        Selection(satellite="CartoSat-3"),
    ],
    minx=91.77, maxx=92.0, miny=25.496, maxy=25.695,
)
```

Importing the package does not print a spinner or configure logging. Opt in when you want records:

```python
from bhoonidhi_downloader.sdk import configure_logging

configure_logging(mode="json")  # or "plain" or "rich"
```

The CLI does this itself. `BHOONIDHI_LOG_FORMAT` and `BHOONIDHI_LOG_LEVEL` choose its output. A dropped satellite or sensor is reported at the default level, and if nothing is left to search the error names that selection.

See the [Python SDK guide](https://geovicco-dev.github.io/bhoonidhi-downloader/sdk/)
for the full walkthrough, the
[API Reference](https://geovicco-dev.github.io/bhoonidhi-downloader/api/)
for every method, and the [notebook examples](https://geovicco-dev.github.io/bhoonidhi-downloader/api/notebooks/auth/)
for runnable worksheets.

## What's actually downloadable

Every scene is searchable and shows up in results. Scenes marked `OpenData_DirectDownload` can be pulled straight to disk with `query download`. The other access types — priced, on-order, and open-but-archived — can't be fetched directly by the CLI, but all of them, including the direct-download ones, can be staged with `bhd cart add` and finished in the Browse &amp; Order portal. So the cart is a single collection path for every scene regardless of access type; `query download` is just the shortcut for the subset that's immediately fetchable.

The satellite/sensor list itself isn't hardcoded anywhere in this tool — `bhd archive list` fetches it live from the portal every time, so it's always current. Run it to see exactly what's searchable today rather than relying on a list here that would just go stale.

A couple of Bhoonidhi-specific quirks worth knowing about going in:

- **No resumable downloads.** The portal doesn't honor HTTP Range requests, so an interrupted download restarts from byte 0 rather than picking up where it left off. `query download` reports this explicitly (`↺ restarted from scratch`) when it happens.
- **Already have it somewhere else?** `query download` checks if a scene's already downloaded and SHA-verified in a different folder before re-fetching it — if it finds one, it'll tell you and ask before wasting bandwidth. `--force` skips the check and downloads anyway.

## Limitations

- Search is bounding-box or point + radius (up to 100km) — no shapefile-based search from CLI  - easy enough using SDK with geopandas or shapely to work around that.
- `query download` fetches only `OpenData_DirectDownload` scenes; priced, on-order, and archived scenes aren't fetched directly. Every access type — including direct-download scenes — can also be staged with `bhd cart add`.
- Cart support stages scenes only. Placing the order — and any payment for priced data — is finished in the Browse &amp; Order portal; there's no order-placement step in the CLI.

## Data usage and attribution

The imagery this tool downloads belongs to ISRO/NRSC and is governed by [Bhoonidhi EULA](https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html), not by this project's MIT license — that license covers the code here, nothing else. What the EULA asks of you:

- **Use your own account.** Every download authenticates with your own Bhoonidhi login. You register and log in as yourself; the tool never shares or bypasses a session.
- **Credit the source.** Anything you publish from this data must carry the caption **ISRO-IRS**.
- **Don't resell the raw data.** Scenes the portal marks as open data are free to use, publish, and build on. The original products just can't be redistributed commercially in their original form — derived and value-added products are fine.
- **Priced and on-order scenes go through the portal.** This tool never bypasses payment: priced and on-order scenes are only staged to the cart, and you complete any order and payment on Bhoonidhi.

## Development

```shell
git clone https://github.com/geovicco-dev/bhoonidhi-downloader.git
cd bhoonidhi-downloader
uv sync --group dev
```

Before committing, run the same checks CI runs:

```shell
uv run ruff check src/
uv run ruff format --check src/
```

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what's changed release to release.

## License

[MIT](LICENSE)
