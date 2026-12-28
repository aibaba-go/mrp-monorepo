"""The search signs of text filters (BR-GEN-012). Never fails: what makes no sense is ignored.

`parse` gives a tree. `matches` applies it to one text; `core/lists.py` turns it into SQL.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Word:
    """The text contains it; `_` is any character, `%` any characters."""

    text: str


@dataclass(frozen=True)
class Empty:
    """`""`: the field has no content."""


@dataclass(frozen=True)
class Not:
    part: "Node"


@dataclass(frozen=True)
class All:
    parts: tuple["Node", ...]


@dataclass(frozen=True)
class OneOf:
    parts: tuple["Node", ...]


type Node = Word | Empty | Not | All | OneOf

_SIGNS = ("&&", "||", '""', "(", ")")


def parse(query: str) -> Node | None:
    """None: the query asks for nothing."""
    return _Parser(_tokens(query)).any_of()


def matches(query: str, value: str) -> bool:
    node = parse(query)
    return node is None or _holds(node, value)


def _holds(node: Node, value: str) -> bool:
    match node:
        case Word(text):
            signs = {"_": ".", "%": ".*"}
            pattern = "".join(signs.get(c, re.escape(c)) for c in text)
            return re.search(pattern, value, re.IGNORECASE | re.DOTALL) is not None
        case Empty():
            return value == ""
        case Not(part):
            return not _holds(part, value)
        case All(parts):
            return all(_holds(part, value) for part in parts)
        case OneOf(parts):
            return any(_holds(part, value) for part in parts)


def _tokens(query: str) -> list[str | Word]:
    """Signs as they are ("-" only where it means "not"), everything else as words."""
    found: list[str | Word] = []
    word = ""
    depth = position = 0

    def end_word() -> None:
        nonlocal word
        if word.strip():
            found.append(Word(word.strip()))
        word = ""

    while position < len(query):
        sign = next((s for s in _SIGNS if query.startswith(s, position)), None)
        before = query[position - 1] if position else " "
        if sign is not None:
            end_word()
            found.append(sign)
            depth += {"(": 1, ")": -1}.get(sign, 0)
            depth = max(depth, 0)
            position += len(sign)
            continue
        character = query[position]
        if character == "-" and (before.isspace() or before in "(&|"):
            end_word()
            found.append("-")
        elif character.isspace() and depth:
            end_word()  # between brackets a space means "and"
        else:
            word += character
        position += 1
    end_word()
    return found


class _Parser:
    def __init__(self, tokens: Sequence[str | Word]) -> None:
        self.tokens = tokens
        self.position = 0
        self.depth = 0

    def _next(self) -> str | Word | None:
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def any_of(self) -> Node | None:
        parts: list[Node] = []
        while True:
            part = self._all_of()
            if part is not None:
                parts.append(part)
            if self._next() != "||":
                break
            self.position += 1
        return _joined(OneOf, parts)

    def _all_of(self) -> Node | None:
        parts: list[Node] = []
        while (token := self._next()) is not None and token != "||":
            if token == ")" and self.depth:
                break
            if token in ("&&", ")"):  # ")" without "("
                self.position += 1
                continue
            part = self._one()
            if part is not None:
                parts.append(part)
        return _joined(All, parts)

    def _one(self) -> Node | None:
        token = self._next()
        self.position += 1
        if isinstance(token, Word):
            return token
        if token == '""':
            return Empty()
        if token == "-":
            following = self._next()
            if following is None or following in ("&&", "||", ")"):
                return None
            part = self._one()
            return None if part is None else Not(part)
        self.depth += 1  # "("
        inner = self.any_of()
        self.depth -= 1
        if self._next() == ")":
            self.position += 1
        return inner


def _joined(kind: type[All] | type[OneOf], parts: list[Node]) -> Node | None:
    if len(parts) < 2:
        return parts[0] if parts else None
    return kind(tuple(parts))
