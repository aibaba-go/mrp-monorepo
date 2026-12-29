"""Rules of estimates (BR-CST-003, 007, BR-PUR-002), with the golden cases of the design."""

from dataclasses import dataclass
from decimal import Decimal as D

import pytest

from app.domain.costing import Part, Work, bought, needed, operation, per_piece, term_for


@dataclass
class Term:
    price: D
    min_quantity: D
    conversion: D = D(1)


def test_ac_cst_04_gc_pur_01_term_for_a_quantity():
    terms = [Term(D(4), D(100)), Term(D("4.5"), D(100)), Term(D(5), D(20)), Term(D(6), D(0))]
    assert [term_for(terms, D(q)).price for q in (150, 50, 10)] == [4, 5, 6]


def test_no_minimum_is_reached():
    assert term_for([Term(D(4), D(100)), Term(D(3), D(50))], D(1)).price == 4
    # the minimum counts in units of the vendor: 2 boxes of 40
    boxes = [Term(D(4), D(2), D(40)), Term(D(9), D(0))]
    assert [term_for(boxes, D(q)).price for q in (79, 80)] == [9, 4]


def work(**more) -> Work:
    zero = {"setup_minutes": D(0), "cycle_minutes": D(0), "fixed_cost": D(0)}
    rest = {"waits": False, "capacity": D(1), "variable_cost": D(0), "hourly_rate": None}
    return Work(**{**zero, **rest, **more})


def test_ac_cst_07_gc_cst_08_full_cycles():
    paint = {"cycle_minutes": D(30), "capacity": D(80), "fixed_cost": D(1), "variable_cost": D(6)}
    assert operation(work(**paint), D(100)) == (60, 13)
    assert operation(work(**paint, hourly_rate=D(60)), D(100)) == (60, 60)


@pytest.mark.parametrize(("quantity", "minutes"), [("1", 32), ("200", 430), ("0.5", 31)])
def test_minutes(quantity, minutes):
    assert operation(work(setup_minutes=D(30), cycle_minutes=D(2)), D(quantity))[0] == minutes


def test_a_rate_of_zero_is_a_rate():
    assert operation(work(fixed_cost=D(5), hourly_rate=D(0)), D(1))[1] == 0


def test_ac_cst_08_waiting():
    dry = work(waits=True, cycle_minutes=D(480))
    assert operation(dry, D(1)) == operation(dry, D(1000)) == (480, 0)


def test_ac_cst_05_a_part_in_several_places():
    """Made part first or last in the BOM: its own needs are complete before it is split up."""
    bolt = Part("bolt", D(10))
    for lines in ([bolt, Part("frame", D(1))], [Part("frame", D(1)), bolt]):
        parts_of = {"table": lines, "frame": [bolt, Part("leg", D(4))], "leg": [Part("bolt", D(2))]}
        assert needed("table", D(3), parts_of) == {"table": 3, "frame": 3, "leg": 12, "bolt": 84}


def test_units_on_the_way_down():
    parts_of = {"table": [Part("varnish", D(500), D(1000))]}
    assert needed("table", D(10), parts_of)["varnish"] == 5


def test_ac_cst_06_boxes_in_another_currency():
    assert bought(D(10), D(400), D("4.85"), D(40)) == D(485)


def test_rounding():
    assert bought(D(1), D(1), D(1), D(3)) == D("0.3333")
    assert per_piece(D(100), D(3)) == D("33.3333")
