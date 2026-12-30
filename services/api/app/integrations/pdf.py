"""PDF files from HTML, with WeasyPrint (FR-DOC-01, 07, 08).

What is printed has nothing but itself: fonts and pictures are inside of it as `data:` addresses,
and every other address is refused, on this server as well as on the network.
"""

import asyncio
import base64
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import cache
from html import escape
from pathlib import Path
from typing import Any

from app.core import paper
from app.core.errors import AppError

_FONTS = Path(__file__).parent.parent / "assets/fonts"
_AT_ONCE = asyncio.Semaphore(2)  # of each process: a large file takes seconds of the processor


def data_address(media_type: str, content: bytes) -> str:
    return f"data:{media_type};base64,{base64.b64encode(content).decode()}"


@cache
def _font_rules() -> str:
    """Complete fonts: with those of the web pages, which are split by script, figures became
    letters (DES-003 §3)."""
    rules = ""
    for weight, name in ((400, "Regular"), (600, "SemiBold")):
        font = (_FONTS / f"IBMPlexSansThai-{name}.ttf").read_bytes()
        source = data_address("font/ttf", font)
        rules += f"@font-face {{ font-family: Plex; font-weight: {weight}; src: url({source}) }}"
    return rules


async def pdf(
    body: str, *, style: str, language: str, title: str, made_at: datetime, identifier: str
) -> bytes:
    """`body` is HTML in which all texts are escaped. The same arguments give the same bytes."""
    document = (
        f'<!doctype html><html lang="{escape(language)}"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>"
        f'<meta name="dcterms.created" content="{made_at:%Y-%m-%dT%H:%M:%SZ}">'
        f"<style>{_font_rules()}{style}</style></head><body>{body}</body></html>"
    )
    async with _AT_ONCE:
        return await asyncio.to_thread(_made, document, identifier.encode())


async def document(
    content: paper.Content,
    kept: Mapping[str, Any],
    logo: str | None,
    *,
    title: str,
    made_at: datetime,
    identifier: str,
) -> bytes:
    """A paper for a customer or a vendor; `kept` and `logo` as for `paper.body`."""
    return await pdf(
        paper.body(content, kept, logo),
        style=paper.STYLE,
        language=content.language,
        title=title,
        made_at=made_at.astimezone(UTC),
        identifier=identifier,
    )


def _made(document: str, identifier: bytes) -> bytes:
    try:
        # here, as its libraries are only in the image and not on every computer
        from weasyprint import HTML
        from weasyprint.text.fonts import FontConfiguration
        from weasyprint.urls import URLFetcher
    except OSError:
        raise AppError(503, "pdf_unavailable", "error.pdf_unavailable") from None
    own: Any = URLFetcher(allowed_protocols={"data"}, allow_redirects=False)
    html: Any = HTML(string=document, url_fetcher=own, base_url=None)
    return html.write_pdf(font_config=FontConfiguration(), pdf_identifier=identifier)
