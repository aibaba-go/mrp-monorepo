"""Golden cases of the business rules (docs/20-requirements/business-rules). They were agreed with
people who know the business: correct the code, never a case, to make one pass (AGENTS.md)."""

from decimal import Decimal as D

import pytest

from app.domain.costing import Part, Work, bought, needed, operation, term_for, total
from app.domain.recipes import part_quantity
from app.domain.sales import document, line_sum
from tests.unit.test_costing import Term


def test_gc_cst_02_parts_of_one_wooden_table():
    prices = {"top": D(5), "leg": D(2), "varnish": D(3)}
    lines = [Part("top", D(1)), Part("leg", D(4)), Part("varnish", D("0.5"))]
    amounts = needed("table", D(1), {"table": lines})
    parts = total([bought(amounts[name], price, D(1), D(1)) for name, price in prices.items()])
    assert parts == D("14.5")


@pytest.mark.parametrize(("hourly_rate", "cost"), [(None, 13), (D(60), 60)])
def test_gc_cst_08_full_cycles_and_an_hourly_rate(hourly_rate, cost):
    work = Work(
        waits=False,
        setup_minutes=D(0),
        cycle_minutes=D(30),
        capacity=D(80),
        fixed_cost=D(1),
        variable_cost=D(6),
        hourly_rate=hourly_rate,
    )
    assert operation(work, D(100)) == (60, cost)


def test_gc_mfg_02_units_of_a_line():
    assert part_quantity(D(500), D(10), D(1000)) == 5


def test_gc_pur_01_priority_and_minimum_quantity():
    terms = [Term(D(4), D(100)), Term(D("4.5"), D(100)), Term(D(5), D(20)), Term(D(6), D(0))]
    assert [term_for(terms, D(q)).price for q in (150, 50, 10)] == [4, 5, 6]


def test_gc_pur_02_price_of_one_piece_in_boxes():
    assert bought(D(1), D(400), D(1), D(40)) == 10


def test_gc_sal_01_discount_on_a_line():
    assert line_sum(D(3), D("9.99"), D(10)) == D("26.97")


def test_gc_sal_02_tax_is_rounded_for_each_line():
    sums = document([line_sum(D(1), D(95), D(0))] * 2, D(0), D("6.75"))
    assert (sums.lines_total, sums.net) == (190, 190)
    assert (sums.tax, sums.gross) == (D("12.82"), D("202.82"))


def test_gc_sal_03_document_discount_and_tax():
    sums = document([line_sum(D(2), D(50), D(0))], D(10), D(20))
    assert (sums.lines_total, sums.net, sums.tax, sums.gross) == (100, 90, 18, 108)
