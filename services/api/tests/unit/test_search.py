"""BR-GEN-012, with the examples of GC-GEN-04 from docs/20-requirements/business-rules/BR-GEN.md."""

import random

import pytest

from app.domain.search import All, Empty, Not, OneOf, Word, matches, parse

GC_GEN_04 = [
    ("t_p", "Table top", True),
    ("table && -plastic", "Plastic table", False),
    ("(leg || top) && -oak", "Table leg", True),
    ('""', "", True),
    ("A-12", "A-12", True),
    ("wood%le", "Wooden table", True),
]


@pytest.mark.parametrize(("query", "value", "found"), GC_GEN_04)
def test_gc_gen_04(query, value, found):
    assert matches(query, value) is found


@pytest.mark.parametrize(
    ("query", "tree"),
    [
        ("table top", Word("table top")),
        ("(table top)", All((Word("table"), Word("top")))),
        ("table -top", All((Word("table"), Not(Word("top"))))),
        ("a || b && c", OneOf((Word("a"), All((Word("b"), Word("c")))))),
        ("-(a || b)", Not(OneOf((Word("a"), Word("b"))))),
        ('-""', Not(Empty())),
        ("a & b | c", Word("a & b | c")),
        # what makes no sense is ignored
        ("", None),
        ("  ", None),
        ("-", None),
        ("&& ||", None),
        ("()", None),
        ("a &&", Word("a")),
        ("|| a", Word("a")),
        (")a)", Word("a")),
        ("((a", Word("a")),
        ("a) && b", All((Word("a"), Word("b")))),
        ("a && - && b", All((Word("a"), Word("b")))),
    ],
)
def test_parse(query, tree):
    assert parse(query) == tree


def test_it_never_fails():
    chosen = random.Random(1)
    for _ in range(5000):
        query = "".join(chosen.choices('ab -&|()"_%\\', k=chosen.randint(0, 30)))
        assert matches(query, "ab") in (True, False)
    assert matches("(" * 200, "x")
    assert matches("-" * 200 + "a", "b") in (True, False)
