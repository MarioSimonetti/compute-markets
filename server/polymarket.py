r"""Pull the compute-price ladders off Polymarket and snapshot them.

There is no listed futures market on compute yet -- but there *is* a traded,
two-sided, cash-settled market on the realised monthly average of a published
H100 rental index, in the form of a ladder of "above $k" binaries.  A ladder of
digitals **is** a distribution: :mod:`compute_markets.implied` turns it into an
implied mean, implied quantiles and an implied log-vol, which is the only
forward-looking observable this project has.

Two rules this module follows, both for the same reason -- a live demo must not
depend on someone else's uptime:

* the dashboard reads a **dated snapshot** committed to the repository, never
  the network, unless ``POLYMARKET_LIVE=1`` is set;
* refreshing is an explicit command that rewrites that file::

      python -m server.polymarket --refresh

The snapshot records what was quoted and when, so a number on screen in the
demo can always be traced to a file rather than to a server that has since
moved.
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

GAMMA = "https://gamma-api.polymarket.com"
SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "polymarket-snapshot.json"

#: Slugs look like ``h100-average-rental-price-in-december-2026``.
LADDER_SLUG = re.compile(
    r"^(?P<chip>h100|h200|b200|b300)-average-rental-price-in-"
    r"(?P<month>[a-z]+)-(?P<year>\d{4})$")
#: Rungs are titled ``Above $3.50``.
RUNG_TITLE = re.compile(r"above\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", re.I)

MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}

#: Side markets worth carrying: they price the *premise* of the business.
EXTRA_SLUGS = ("gpu-compute-futures-traded-in-the-us-by",)

# A generic client name: the request carries nothing about who is running it.
UA = "compute-markets-research/1.0"


def _get(path: str, timeout: float = 30.0, **query: str) -> object:
    url = f"{GAMMA}/{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return json.loads(r.read().decode())


def _f(x: object, default: float = 0.0) -> float:
    try:
        return float(x)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _rungs(markets: list[dict]) -> list[dict]:
    """One rung per "above $k" binary, priced at the mid of its own book.

    The mid is used rather than the last trade: these books quote a cent wide
    and the last print can sit on either side of it, which on a twelve-rung
    ladder is enough to break monotonicity for no informational reason.  The
    bid and the ask are both kept so the implied mean can be quoted as a range
    rather than as a point.
    """
    out: list[dict] = []
    for m in markets:
        hit = RUNG_TITLE.search(str(m.get("groupItemTitle") or m.get("question") or ""))
        if not hit:
            continue
        bid, ask = _f(m.get("bestBid"), -1.0), _f(m.get("bestAsk"), -1.0)
        if bid < 0 or ask < 0 or ask < bid:
            prices = m.get("outcomePrices")
            if isinstance(prices, str):
                prices = json.loads(prices)
            last = _f(prices[0] if prices else None, -1.0)
            if last < 0:
                continue
            bid = ask = last
        out.append({
            "strike": float(hit.group(1)),
            "bid": round(bid, 4),
            "ask": round(ask, 4),
            "mid": round(0.5 * (bid + ask), 4),
            "liquidity": round(_f(m.get("liquidity")), 2),
            "volume": round(_f(m.get("volume")), 2),
        })
    out.sort(key=lambda r: r["strike"])
    return out


def _window(year: int, month: int, today: date) -> tuple[float, float]:
    """Delivery window of a monthly-average contract, in years from today.

    The contract settles on the arithmetic mean of the index over a calendar
    month, which is exactly the strip convention the curve already uses -- so
    the comparable model number is the strip price over the same window, not a
    point on the curve.
    """
    start = date(year, month, 1)
    end = date(year + (month == 12), (month % 12) + 1, 1)
    t1 = max((start - today).days, 0) / 365.25
    t2 = max((end - today).days, 1) / 365.25
    return round(t1, 6), round(t2, 6)


def fetch(today: date | None = None, limit: int = 60,
          timeout: float = 30.0) -> dict:
    """Fetch every open rental-price ladder, plus the side markets.

    ``timeout`` is per HTTP call.  :mod:`server.feed` sets it well below the
    default when the fetch is on a request's critical path: a live panel that
    hangs for thirty seconds is worse than one that falls back to the snapshot
    in five.
    """
    today = today or datetime.now(timezone.utc).date()
    found = _get("public-search", timeout=timeout, q="average rental price",
                 limit_per_type=str(limit))
    ladders: list[dict] = []
    for ev in (found or {}).get("events", []):  # type: ignore[union-attr]
        hit = LADDER_SLUG.match(str(ev.get("slug") or ""))
        if not hit or ev.get("closed"):
            continue
        month = MONTHS.get(hit.group("month"))
        if month is None:
            continue
        year = int(hit.group("year"))
        rungs = _rungs(ev.get("markets") or [])
        if len(rungs) < 4:
            continue                      # too few quotes to be a distribution
        t1, t2 = _window(year, month, today)
        ladders.append({
            "slug": ev["slug"],
            "chip": hit.group("chip").upper(),
            "month": f"{year}-{month:02d}",
            "label": f"{hit.group('month').title()[:3]} {str(year)[2:]}",
            "t1": t1,
            "t2": t2,
            "liquidity": round(_f(ev.get("liquidity")), 2),
            "volume": round(_f(ev.get("volume")), 2),
            "index": str(ev.get("markets", [{}])[0].get("resolutionSource") or ""),
            "rungs": rungs,
        })
    ladders.sort(key=lambda d: (d["chip"], d["t1"]))

    extras: list[dict] = []
    for slug in EXTRA_SLUGS:
        try:
            evs = _get("events", timeout=timeout, slug=slug)
        except Exception:                 # a side market is never load-bearing
            continue
        for ev in evs or []:              # type: ignore[union-attr]
            for m in ev.get("markets") or []:
                bid, ask = _f(m.get("bestBid")), _f(m.get("bestAsk"))
                extras.append({
                    "slug": ev.get("slug"),
                    "question": str(ev.get("title") or ""),
                    "outcome": str(m.get("groupItemTitle") or ""),
                    "probability": round(0.5 * (bid + ask), 4),
                    "liquidity": round(_f(ev.get("liquidity")), 2),
                })

    return {
        "source": "Polymarket (Gamma API)",
        "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "as_of_date": today.isoformat(),
        "note": ("Binary 'above $k' ladders on the arithmetic mean of a "
                 "published GPU rental index over a calendar month. Prices are "
                 "mid of the on-book bid and ask."),
        "ladders": ladders,
        "extras": extras,
    }


def load(path: Path | None = None) -> dict:
    """Read the committed snapshot.  No network, by design."""
    p = path or SNAPSHOT
    if not p.exists():
        return {"source": "", "fetched_utc": "", "as_of_date": "",
                "ladders": [], "extras": [], "missing": True}
    return json.loads(p.read_text())


def save(data: dict, path: Path | None = None) -> Path:
    p = path or SNAPSHOT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1) + "\n")
    return p


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true",
                    help="fetch from Polymarket and rewrite the snapshot")
    args = ap.parse_args()
    if not args.refresh:
        d = load()
        print(f"snapshot {SNAPSHOT}\nfetched {d.get('fetched_utc') or '(never)'}"
              f"\n{len(d.get('ladders', []))} ladders, "
              f"{len(d.get('extras', []))} side markets")
        return
    data = fetch()
    p = save(data)
    chips = sorted({d["chip"] for d in data["ladders"]})
    print(f"wrote {p}: {len(data['ladders'])} ladders "
          f"({', '.join(chips)}), {len(data['extras'])} side markets")


if __name__ == "__main__":
    main()
