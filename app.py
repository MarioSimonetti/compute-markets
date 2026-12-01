#!/usr/bin/env python
"""Compute-markets pricing dashboard.

Run with::

    ./run.sh                    # or
    python app.py --port 8060

Then open http://127.0.0.1:8060.
"""

from __future__ import annotations

import argparse

import dash_bootstrap_components as dbc
from dash import Dash, dcc, html

from dashboard import theme
from dashboard.controls import register_sync
from dashboard.tabs import (cost, creditrisk, forward, modelrisk, overview,
                            quote, spotdyn, structure, structured)

TABS = [overview, cost, structure, spotdyn, forward, structured, creditrisk,
        quote, modelrisk]


def build_app() -> Dash:
    theme.install()
    app = Dash(
        __name__,
        title="Compute Markets · pricing stack",
        external_stylesheets=[dbc.themes.DARKLY],
        suppress_callback_exceptions=False,
    )

    app.layout = html.Div([
        html.Div([
            html.Div("Compute Markets", className="app-title"),
            html.Div("Structural pricing for compute capacity as a tradeable "
                     "asset — cost floor to reservation quote",
                     className="app-sub"),
            html.Div("every parameter is shared across tabs · panels print "
                     "their own recompute time", className="app-badge"),
        ], className="app-header"),
        html.Div(
            dbc.Tabs(
                [dbc.Tab(m.layout(), label=m.TITLE, tab_id=m.TAB_ID)
                 for m in TABS],
                id="tabs", active_tab=TABS[0].TAB_ID,
            ),
            className="app-body",
        ),
    ])

    register_sync(app)
    for m in TABS:
        m.register(app)
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8060)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    app = build_app()
    app.run(host=args.host, port=args.port, debug=args.debug,
            dev_tools_hot_reload=False)


if __name__ == "__main__":
    main()
