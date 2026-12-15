"""The SciPy stand-in for lap.lapjv must give the tracker the same answer format."""
import numpy as np

from traffic.detector import _lapjv_scipy


def test_matches_cheap_pairs_and_leaves_expensive_ones():
    cost = np.array([[0.1, 0.9, 0.9],
                     [0.9, 0.2, 0.9],
                     [0.9, 0.9, 0.95]])
    _, x, y = _lapjv_scipy(cost, extend_cost=True, cost_limit=0.8)
    assert list(x) == [0, 1, -1]          # row 2's best pair costs 0.95 > limit -> new track
    assert list(y) == [0, 1, -1]


def test_empty_and_rectangular():
    _, x, y = _lapjv_scipy(np.zeros((0, 3)), cost_limit=0.5)
    assert len(x) == 0 and list(y) == [-1, -1, -1]
    _, x, y = _lapjv_scipy(np.array([[0.3, 0.1]]), cost_limit=0.5)
    assert list(x) == [1] and list(y) == [-1, 0]
