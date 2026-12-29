"""Sums of a sales document (BR-SAL-001 to 004, 012)."""

from decimal import Decimal as D

import pytest

from app.domain.sales import decimals_of, document, line_sum, margin, suggested_price


def test_nothing_costs_nothing():
    sums = document([D(0)], D(10), D(7))
    assert (sums.lines_total, sums.discount, sums.tax, sums.gross) == (0, 0, 0, 0)
    assert document([], D(0), D(7)).gross == 0


def test_the_discount_is_shared_by_the_lines_before_the_tax():
    # 3 × 33.33 with 10 %: each line has 29.997 left, of which 7 % are 2.0998
    sums = document([D("33.33")] * 3, D(10), D(7))
    assert (sums.discount, sums.net, sums.tax) == (D("10.00"), D("89.99"), D("6.30"))
    assert sums.gross == D("96.29")


def test_all_is_given_away():
    sums = document([D(100)], D(100), D(7))
    assert (sums.net, sums.tax, sums.gross) == (0, 0, 0)


def test_yen_have_no_decimals():
    assert (decimals_of("JPY"), decimals_of("THB")) == (0, 2)
    assert line_sum(D(3), D("33.5"), D(0), 0) == 101  # 100.5, half up
    sums = document([D(101)], D(5), D(10), 0)
    assert (sums.discount, sums.net, sums.tax, sums.gross) == (5, 96, 10, 106)


def test_ac_inq_19_proposed_price_and_margin():
    price = suggested_price(D("14.5"), D(40), D(1))
    assert price == D("20.30")
    assert margin(price, D(0), D(0), D(1), D("14.5")) == D("28.6")


def test_costs_in_another_currency():
    # 1 USD = 35 THB
    assert suggested_price(D(70), D(25), D(35)) == D("2.50")
    assert margin(D("2.50"), D(0), D(0), D(35), D(70)) == 20


@pytest.mark.parametrize(
    ("price", "discounts", "expected"),
    [
        (D(100), (D(10), D(10)), D("38.3")),
        (D(40), (D(0), D(0)), D("-25.0")),
        (D(0), (D(0), D(0)), None),
    ],
)
def test_margin_of_what_is_really_paid(price, discounts, expected):
    assert margin(price, *discounts, D(1), D(50)) == expected


def test_absurd_numbers_give_absurd_results_and_no_error():
    most = D("99999999999999.9999")
    assert document([line_sum(most, most, D(0))], D(0), D(100)).gross > 10**28
