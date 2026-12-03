"""Your indicators go here. They register automatically and are lookahead-tested.

Template:

    @indicator(family="momentum")
    def gap_up(p, min_gap=0.02):
        '''Opened at least `min_gap` above yesterday's close (1) or not (0).'''
        return (p.open / p.close.shift(1) - 1 > min_gap).astype(float)

Then use it anywhere by name: `python -m analyst screen gap_up:min_gap=0.03@rank`

What the panel `p` gives you (date x ticker tables unless noted):
    p.open, p.high, p.low, p.close, p.volume, p.ret, p.dollar_volume, p.universe
    p.market_ret, p.market_index, p.regime     (date-indexed Series)
    p.macro                                    (date x FRED series id)
"""
from __future__ import annotations

import numpy as np  # noqa: F401
import pandas as pd  # noqa: F401

from analyst.indicators import indicator  # noqa: F401
