# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
import pandas as pd

from finrep.privacy import suppress


def _t(people):
    return pd.DataFrame({"period": 1, "people": people, "usd": [100.0 * n for n in people]})


def test_no_small_cells_nothing_hidden():
    assert not suppress(_t([5, 8, 3]), "people", "usd", by="period").any()


def test_single_small_cell_gets_a_complement():
    h = suppress(_t([1, 8, 3, 14]), "people", "usd", by="period")
    assert h.tolist() == [True, False, True, False]  # 1 person + next-smallest (3)


def test_hidden_cells_reach_min_cell_people():
    t = _t([1, 1, 9, 12])
    h = suppress(t, "people", "usd", by="period")
    assert t.loc[h, "people"].sum() >= 3 and h.sum() >= 2


def test_cannot_recover_a_hidden_cell_from_the_total():
    t = _t([2, 4, 6])
    h = suppress(t, "people", "usd", by="period")
    assert h.sum() >= 2  # total − visible = sum of >= 2 hidden cells


def test_groups_are_independent():
    t = pd.concat(
        [_t([1, 9, 9]).assign(period=1), _t([9, 9, 9]).assign(period=2)], ignore_index=True
    )
    h = suppress(t, "people", "usd", by="period")
    assert h[t.period == 2].sum() == 0 and h[t.period == 1].sum() == 2
