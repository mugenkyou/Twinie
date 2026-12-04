"""Helpers of the experimental yield research (the full run is minutes long and is not part of the suite)."""
import numpy as np
import pandas as pd

from twinie.evaluation.yield_research import EXPERIMENTAL, LAG, add_lags, block_resample


def test_lags_align_and_drop_the_binary_column():
    df = pd.DataFrame({"a": np.arange(6.0), "failure": [0, 1, 0, 1, 0, 1]})
    out = add_lags(df)
    assert len(out) == 5 and f"a{LAG}" in out and f"failure{LAG}" not in out
    assert (out["a"] - out[f"a{LAG}"] == 1).all()


def test_block_resample_keeps_contiguous_blocks_in_time_order():
    df = pd.DataFrame({"t": np.arange(1000)})
    out = block_resample(df, 200, 50, seed=1)
    assert len(out) == 200
    blocks = out["t"].to_numpy().reshape(4, 50)
    assert (np.diff(blocks, axis=1) == 1).all() and (np.diff(blocks[:, 0]) > 0).all()
    assert block_resample(df, 200, 50, 1).equals(out) and "EXPERIMENTAL" in EXPERIMENTAL
