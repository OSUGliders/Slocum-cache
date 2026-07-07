# Slocum-cache

A de-duplicated master collection of Slocum glider **sensor-cache files**, harvested
from every OSU glider deployment.

## Background

Every Slocum glider data file (`*.dbd`, `*.sbd`, `*.ebd`, …) is decoded with the help
of a **cache file** that lists the sensors — their name, size, units, and position in
the record. Each cache is named by an 8-hex-character **CRC** of its sensor set, and the
`dbd`/`dba` decoding tools look the cache up by that name. The same cache recurs across
many deployments, and on disk it shows up in three forms:

| Form | Example | Notes |
|------|---------|-------|
| `.cac`        | `0c5713c8.cac` | plain text (preferred) |
| no suffix     | `382d3d47`     | plain text, uncompressed |
| `.ccc`        | `f379a167.ccc` | TWR LZ4-compressed |

This repository consolidates all of them into **one file per CRC**, so there is a single
authoritative place to find any cache a deployment needs.

## Contents

- **415 `*.cac`** — plain-text cache files, one per CRC, all lowercase names.
- **14 `*.ccc`** — compressed caches for CRCs that exist *only* in compressed form; kept
  as-is (not decompressed). They are:
  `13ed027b`, `3dad53d0`, `410182b4`, `460c026a`, `473fd422`, `7c0c97a4`, `84c0d3a8`,
  `91973492`, `9d52b2a0`, `a55e568d`, `bae75ddd`, `c723a72a`, `eae6d75c`, `f379a167`.
- **`Z_collect_caches.py`** — the harvester that (re)builds this directory.

Total: **429 distinct CRCs**, gathered from **257 deployments** plus additional caches
pulled from gliderfs2 (`fs2:/data/tpw/cache`).

## How it is built

`Z_collect_caches.py` scans the sibling deployment trees (`../slocum-raw/2*`, or `../2*`
when run from inside `slocum-raw/`) for cache files in all three forms and keeps one copy
per CRC, choosing the source by this preference order:

1. `.cac` (plain text)
2. no-suffix (plain text, uncompressed)
3. `.ccc` (compressed)

`.cac` and no-suffix sources are written here as `<crc>.cac`; a CRC available only as
`.ccc` is copied in unchanged as `<crc>.ccc`.

### Consistency check

Files sharing a CRC should describe the same sensor set. The harvester verifies this by
comparing the active-sensor records — the lines beginning with `s: T` — under a
deliberately tolerant filter:

- carriage returns stripped and runs of whitespace collapsed (so CRLF/LF and spacing
  differences do not matter), and
- the **third column ignored**. That column is the sensor's index in the glider's
  *masterdata* table, which shifts between firmware/masterdata versions even when the
  sensor set is identical:

  ```
  s: T  0  0 4 c_battpos in      # one glider
  s: T 74  0 4 c_battpos in      # another glider, same sensor
        ^^ third column — ignored
  ```

Any CRC whose readable sources disagree under this filter is reported as a conflict.
The current collection has **no conflicts**.

## Regenerating / updating

```sh
./Z_collect_caches.py --dry-run   # preview what would be added
./Z_collect_caches.py             # add any new CRCs
./Z_collect_caches.py --verbose   # list every action
```

The run is idempotent — CRCs already present are left untouched — so it is safe to re-run
after new deployments land. The harvester only reads the local deployment trees; caches
pulled from gliderfs2 are already committed here and are simply left in place on re-runs.

## Decompressing a `.ccc`

The `.ccc` files are left compressed. If you need a plain-text `.cac` for one of them,
use the TWR tool (writes into a directory):

```sh
decompressTWR -o . f379a167.ccc      # produces f379a167.cac
```

Drop the resulting `.cac` in here and the next harvest run will prefer it automatically.
