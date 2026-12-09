r"""The live side of the traded market, with the committed snapshot underneath.

:mod:`server.polymarket` offers two ways to read the same ladders: a dated file
in the repository, and the network.  The pricing tabs use the file on purpose --
every number in the annex and on the forward-curve screen has to be
reproducible from this repository six months from now, and a snapshot is the
only way to promise that.

The markets tab is the other half of that trade.  It quotes the book **as it
stands**, which means it depends on somebody else's uptime, so most of what is
here is about what happens when that dependency fails:

* **the snapshot is the floor.**  There is no state in which this module
  returns nothing.  A failed pull leaves the last good feed -- or the committed
  file -- on screen, and the response says which of the two you are looking at.
* **nothing blocks a page load.**  A request that finds the feed stale kicks a
  refresh onto a worker thread and serves what it already has; the fresher
  numbers arrive on the next poll a second or two later.  Only the explicit
  refresh button waits.
* **a failure is cooled off, not retried in a loop.**  ``ATTEMPT_GAP`` stops a
  dead endpoint turning every subsequent request into its own timeout.
* **one word turns the network off.**  ``POLYMARKET_LIVE=0`` pins the whole app
  to the committed snapshot, which is the setting you want on conference-room
  Wi-Fi, and it is an environment variable rather than a code change.

Every feed carries its provenance -- mode, fetch time, age, and the error if
there was one -- because a live number with no timestamp on it is worth less
than a dated one.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from . import polymarket

#: How long a pull stays current.  These books quote a cent wide and move on
#: the minute, so this is short -- but not so short that a tab left open on a
#: desk turns into a polling client against someone else's API.
TTL = 90.0

#: Cool-off after a failed pull.  Without it, one unreachable host makes every
#: request pay the timeout again.
ATTEMPT_GAP = 25.0

#: Retries inside a single pull.  The TLS handshake to this host fails outright
#: every so often and succeeds immediately on a second try, which is a retry's
#: job rather than a fallback's.
ATTEMPTS = 3

#: Hard ceiling on one HTTP call, well inside a browser's patience.
TIMEOUT = 12.0


@dataclass(frozen=True, slots=True)
class Feed:
    """One reading of the book, with where it came from attached.

    ``rev`` is the useful field for the caller: it increments on every
    successful pull and on nothing else, so it can be used directly as a cache
    key for work derived from this feed.
    """

    data: dict
    #: ``live`` (pulled this session), ``snapshot`` (the committed file) or
    #: ``off`` (the network is disabled and the file is all there is).
    mode: str
    rev: int
    fetched_utc: str
    as_of: str
    #: When the network was last tried, successfully or not.
    checked_utc: str
    #: Seconds since the pull; ``None`` for the snapshot, which is dated
    #: instead.
    age_s: float | None
    error: str
    elapsed_ms: float
    #: A pull is in flight, so a later poll will carry fresher numbers.
    refreshing: bool

    @property
    def n_ladders(self) -> int:
        return len(self.data.get("ladders", []))

    @property
    def live(self) -> bool:
        return self.mode == "live"


def enabled() -> bool:
    """Whether this process may touch the network at all."""
    v = os.environ.get("POLYMARKET_LIVE", "1").strip().lower()
    return v not in {"0", "off", "false", "no", ""}


_lock = threading.Lock()
_snapshot: dict | None = None
_live: dict | None = None
_live_at = 0.0           # monotonic, so a clock change cannot age the feed
_rev = 0
_checked = ""
_error = ""
_elapsed = 0.0
_last_try = 0.0          # monotonic
_worker: threading.Thread | None = None


def _snap() -> dict:
    """The committed snapshot, read once."""
    global _snapshot
    if _snapshot is None:
        _snapshot = polymarket.load()
    return _snapshot


def _pull() -> None:
    """One refresh attempt, run on the worker thread.  Never raises."""
    global _live, _live_at, _rev, _checked, _error, _elapsed
    t0 = time.monotonic()
    data: dict | None = None
    err = ""
    for i in range(ATTEMPTS):
        try:
            data = polymarket.fetch(timeout=TIMEOUT)
            err = ""
            break
        except Exception as exc:                  # noqa: BLE001 -- never fatal
            err = f"{type(exc).__name__}: {exc}"[:200]
            data = None
            if i + 1 < ATTEMPTS:
                time.sleep(0.4 * (i + 1))
    ms = 1000.0 * (time.monotonic() - t0)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _lock:
        _checked, _elapsed = now, ms
        if data is not None and data.get("ladders"):
            _live, _live_at, _rev, _error = data, time.monotonic(), _rev + 1, ""
        else:
            # An empty result counts as a failure even if it arrived with a
            # 200: putting zero ladders on screen would read as "the market
            # closed" rather than "the search returned nothing".
            _error = err or "the response carried no ladders"


def current() -> Feed:
    """The feed as it stands, without touching the network."""
    with _lock:
        live, at, rev = _live, _live_at, _rev
        checked, err, ms = _checked, _error, _elapsed
        busy = _worker is not None and _worker.is_alive()

    if live is not None:
        return Feed(data=live, mode="live", rev=rev,
                    fetched_utc=str(live.get("fetched_utc", "")),
                    as_of=str(live.get("as_of_date", "")),
                    checked_utc=checked, age_s=time.monotonic() - at,
                    error=err, elapsed_ms=ms, refreshing=busy)

    d = _snap()
    off = not enabled()
    return Feed(data=d, mode="off" if off else "snapshot", rev=rev,
                fetched_utc=str(d.get("fetched_utc", "")),
                as_of=str(d.get("as_of_date", "")),
                checked_utc=checked, age_s=None,
                error=("live feed disabled (POLYMARKET_LIVE=0)" if off else err),
                elapsed_ms=ms, refreshing=busy)


def _kick(*, force: bool = False) -> threading.Thread | None:
    """Start a pull unless one is running, or one just failed."""
    global _worker, _last_try
    if not enabled():
        return None
    with _lock:
        if _worker is not None and _worker.is_alive():
            return _worker
        if not force and _error and time.monotonic() - _last_try < ATTEMPT_GAP:
            return None
        _last_try = time.monotonic()
        _worker = threading.Thread(target=_pull, name="polymarket-feed",
                                   daemon=True)
        _worker.start()
        return _worker


def get(*, block: bool = False, force: bool = False,
        timeout: float = 20.0) -> Feed:
    """The freshest feed available now.

    With ``block`` false -- the normal path -- this returns immediately and a
    stale feed only *schedules* its replacement, so a slider drag is never
    held up by an HTTP round trip.  The refresh button sets ``block`` and
    ``force``, because a button that returns before anything changed is a
    button that looks broken.

    ``force`` overrides the TTL and the cool-off after a failure.  It does not
    override ``POLYMARKET_LIVE=0``: that switch exists so the app can be
    promised not to touch the network, and a promise with a button that breaks
    it is not one.
    """
    if not enabled():
        return current()
    st = current()
    if force or not (st.live and (st.age_s or 1e9) < TTL):
        t = _kick(force=force)
        if t is not None and block:
            t.join(timeout)
    return current()


def start() -> None:
    """Warm the feed at start-up, without delaying the first page load."""
    if enabled():
        _kick()
