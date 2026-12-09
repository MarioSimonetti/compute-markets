#!/usr/bin/env python
"""Compute-markets pricing stack -- API and dashboard server.

Run with::

    ./run.sh                     # builds the front end if needed, then serves
    python app.py --port 8060

Then open http://127.0.0.1:8060.
"""

from __future__ import annotations

import argparse

from server import feed
from server.api import create_app


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8060)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    app = create_app()
    # The first visitor should already see live prices on the markets tab, so
    # the pull starts here on a worker thread rather than on their request.
    # Deliberately not in `create_app`: constructing an app should not open a
    # socket, or every test that builds one becomes a network test.
    feed.start()
    print(f"Serving on http://{args.host}:{args.port}"
          + ("" if feed.enabled() else "  (POLYMARKET_LIVE=0: snapshot only)"))
    app.run(host=args.host, port=args.port, debug=args.debug,
            threaded=True)


if __name__ == "__main__":
    main()
