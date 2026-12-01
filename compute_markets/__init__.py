"""Structural pricing models for compute capacity as a tradeable asset.

The stack is deliberately layered so that each layer can be defended on its own:

    lcoc.py       cost floor      -- what it costs to produce a GPU-hour
    structure.py  equilibrium     -- where supply and demand clear above that floor
    spot.py       dynamics        -- how the clearing price moves
    curve.py      forward curve   -- risk-neutral expectation + risk premium
    credit.py     counterparty    -- CVA with wrong-way risk
    structured.py optionality     -- take-or-pay with volume flex (swing, LSMC)
    quote.py      reservation     -- mid -> defensible bid/offer
    uq.py         model risk      -- parameter uncertainty, variance budget, Sobol

The level of a price comes from `lcoc` + `structure`; the distribution around it
comes from `spot`.  Nothing in `curve` invents a level that the structural layer
cannot account for -- which is the only honest way to quote a forward in a market
with no observable forward.
"""

__all__ = [
    "lcoc",
    "structure",
    "spot",
    "curve",
    "credit",
    "structured",
    "quote",
    "uq",
    "rng",
]
