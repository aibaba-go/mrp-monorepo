"""Rules of stock (BR-INV, BR-CST-002, 011)."""

from decimal import Decimal as D
from random import Random

import pytest

from app.domain.inventory import (
    average_cost,
    take_counted,
    take_in_order,
    value_of,
    value_out,
)


def test_gc_cst_01_weighted_average_of_the_lots():
    assert average_cost(D(50), value_of(D(20), D(5)) + value_of(D(30), D(6))) == D("5.6")
    assert average_cost(D(0), D(0)) == 0


def test_ac_inv_26_the_last_piece_takes_the_rest():
    left, value, out = D(3), D(100), list[D]()
    while left:
        out.append(value_out(D(1), left, value, D("33.333333")))
        left, value = left - 1, value - out[-1]
    assert (out, value) == ([D("33.33"), D("33.33"), D("33.34")], 0)


def test_many_cheap_pieces():
    """30,000 screws for 100.00 (A-04)."""
    assert value_of(D(30_000), D("0.003333")) == D("99.99")
    assert value_of(D(30_000), D("0.0033")) == 99


@pytest.mark.parametrize(
    ("wanted", "taken"),
    [("60", ["50", "10"]), ("50", ["50"]), ("0", []), ("-3", []), ("80", ["50", "30"])],
)
def test_oldest_first(wanted, taken):
    assert take_in_order(D(wanted), [D(50), D(30), D(20)]) == [D(one) for one in taken]


def test_whatever_is_taken_nothing_is_left_over():
    chance = Random(7)
    for _ in range(2000):
        parts = [D(chance.randint(1, 10**9)) / 10_000 for _ in range(chance.randint(1, 12))]
        unit_cost = D(chance.randint(0, 10 ** chance.randint(1, 10))) / 1_000_000
        left = sum(parts, D(0))
        value = value_of(left, unit_cost)
        for part in parts:
            out = value_out(part, left, value, unit_cost)
            assert 0 <= out <= value
            left, value = left - part, value - out
        assert (left, value) == (0, 0)


def test_gc_inv_04_free_goods_go_before_booked_ones():
    lots, booked = [(D(50), D(30))], [(0, D(12)), (0, D(18))]  # the least urgent first
    assert take_counted(D(20), lots, booked) == ([0, 0], [D(20)])
    assert take_counted(D(25), lots, booked) == ([D(5), 0], [D(25)])
    assert take_counted(D(50), lots, booked) == ([D(12), D(18)], [D(50)])


def test_whatever_is_not_there_is_taken_exactly_once():
    chance = Random(11)
    for _ in range(2000):
        lots, booked = list[tuple[D, D]](), list[tuple[int, D]]()
        for place in range(chance.randint(1, 4)):
            left = chance.randint(1, 30)
            kept = chance.randint(0, left)
            lots.append((D(left), D(kept)))
            first = chance.randint(0, kept)
            booked += [(place, D(part)) for part in (first, kept - first) if part]
        chance.shuffle(booked)
        short = D(chance.randint(1, int(sum(left for left, _ in lots))))
        given, taken = take_counted(short, lots, booked)
        assert sum(taken) == short
        assert sum(given) == max(short - sum(left - kept for left, kept in lots), 0)
        assert all(0 <= part <= much for part, (_, much) in zip(given, booked, strict=True))
        for place, (left, kept) in enumerate(lots):  # what stays booked is still there
            gone = sum(part for part, (lot, _) in zip(given, booked, strict=True) if lot == place)
            assert kept - gone <= left - taken[place]
