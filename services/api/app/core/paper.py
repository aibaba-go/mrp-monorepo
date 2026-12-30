"""What customers and vendors get on paper, in Thai or English (FR-DOC-01, 09, 10): quotations,
confirmations of orders, and purchase orders.

What a sent quotation prints is either part of the version, which never changes after that, or in
its `document`, which was kept at that moment. So nothing here may change what quotations look like
without a new look for those that are sent from then on (FR-DOC-07).
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from html import escape
from typing import Any, Literal

from app.core.fields import plain
from app.domain import sales

_THAI = re.compile(r"[฀-๿]")
_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "th": "มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม",
}
_TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "quotation": "Quotation",
        "confirmation": "Order confirmation",
        "purchase": "Purchase order",
        "delivery_note": "Delivery note",
        "order": "Order",
        "draft": "DRAFT",
        "canceled": "CANCELED",
        "number": "Number",
        "version": "Version",
        "date": "Date",
        "valid": "Valid until",
        "reference": "Your reference",
        "deliver_on": "Delivery date",
        "customer": "Customer",
        "vendor": "Vendor",
        "tax_id": "Tax ID",
        "head_office": "Head office",
        "branch": "Branch {n}",
        "attention": "Attention",
        "phone": "Tel.",
        "subject": "Subject",
        "no": "No.",
        "description": "Description",
        "part_no": "Part no. {n}",
        "lot": "Lot {n}",
        "day": "Delivery date",
        "quantity": "Quantity",
        "unit": "Unit",
        "price": "Unit price",
        "discount": "Discount",
        "amount": "Amount",
        "sum": "Subtotal",
        "discount_of": "Discount {n}%",
        "net": "After discount",
        "tax_of": "VAT {n}%",
        "fees": "Freight and other costs",
        "gross": "Total",
        "choose": "Please choose a quantity. VAT {n}% is not included.",
        "choose_discount": "A discount of {n}% on the total is not yet taken off.",
        "payment": "Payment",
        "invoice_date": "Within {n} days of the invoice date",
        "end_of_month": "Within {n} days of the end of the month of the invoice",
        "at_once": "On receipt of the invoice",
        "ship_to": "Deliver to",
        "delivery": "Delivery",
        "notes": "Notes",
        "offered_by": "Offered by",
        "accepted_by": "Accepted by the customer",
        "confirmed_by": "Confirmed by",
        "ordered_by": "Ordered by",
        "vendor_accepts": "Accepted by the vendor",
        "delivered_by": "Delivered by",
        "received_by": "Received by",
        "signed_on": "Date",
        "page": "Page",
    },
    "th": {
        "quotation": "ใบเสนอราคา",
        "confirmation": "ใบยืนยันคำสั่งซื้อ",
        "purchase": "ใบสั่งซื้อ",
        "delivery_note": "ใบส่งของ",
        "order": "คำสั่งซื้อเลขที่",
        "draft": "ฉบับร่าง",
        "canceled": "ยกเลิก",
        "number": "เลขที่",
        "version": "ฉบับที่",
        "date": "วันที่",
        "valid": "ยืนราคาถึงวันที่",
        "reference": "เลขที่อ้างอิงของท่าน",
        "deliver_on": "วันที่ส่งมอบ",
        "customer": "ลูกค้า",
        "vendor": "ผู้ขาย",
        "tax_id": "เลขประจำตัวผู้เสียภาษี",
        "head_office": "สำนักงานใหญ่",
        "branch": "สาขาที่ {n}",
        "attention": "ผู้ติดต่อ",
        "phone": "โทร.",
        "subject": "เรื่อง",
        "no": "ลำดับ",
        "description": "รายการ",
        "part_no": "รหัสสินค้า {n}",
        "lot": "ล็อต {n}",
        "day": "วันที่ส่งมอบ",
        "quantity": "จำนวน",
        "unit": "หน่วย",
        "price": "ราคาต่อหน่วย",
        "discount": "ส่วนลด",
        "amount": "จำนวนเงิน",
        "sum": "รวมเป็นเงิน",
        "discount_of": "ส่วนลด {n}%",
        "net": "ยอดหลังหักส่วนลด",
        "tax_of": "ภาษีมูลค่าเพิ่ม {n}%",
        "fees": "ค่าขนส่งและค่าใช้จ่ายอื่น",
        "gross": "จำนวนเงินรวมทั้งสิ้น",
        "choose": "กรุณาเลือกจำนวนที่ต้องการ ราคาข้างต้นยังไม่รวมภาษีมูลค่าเพิ่ม {n}%",
        "choose_discount": "ราคาข้างต้นยังไม่ได้หักส่วนลด {n}% จากยอดรวม",
        "payment": "เงื่อนไขการชำระเงิน",
        "invoice_date": "ภายใน {n} วัน นับจากวันที่ในใบแจ้งหนี้",
        "end_of_month": "ภายใน {n} วัน นับจากวันสิ้นเดือนของใบแจ้งหนี้",
        "at_once": "ชำระเมื่อได้รับใบแจ้งหนี้",
        "ship_to": "สถานที่ส่งมอบ",
        "delivery": "การส่งมอบ",
        "notes": "หมายเหตุ",
        "offered_by": "ผู้เสนอราคา",
        "accepted_by": "ลูกค้าผู้อนุมัติ",
        "confirmed_by": "ผู้ยืนยัน",
        "ordered_by": "ผู้สั่งซื้อ",
        "vendor_accepts": "ผู้ขายผู้รับคำสั่งซื้อ",
        "delivered_by": "ผู้ส่งของ",
        "received_by": "ผู้รับของ",
        "signed_on": "วันที่",
        "page": "หน้า",
    },
}
# What the other side is called, and who signs: we, and they.
_KINDS = {
    "quotation": ("customer", "offered_by", "accepted_by"),
    "confirmation": ("customer", "confirmed_by", "accepted_by"),
    "purchase": ("vendor", "ordered_by", "vendor_accepts"),
    "delivery_note": ("customer", "delivered_by", "received_by"),
}
STYLE = """
@page { size: A4; margin: 14mm 14mm 18mm;
  @bottom-left { content: string(code); font: 8pt Plex, sans-serif; color: #555 }
  @bottom-right { content: string(page) " " counter(page) " / " counter(pages);
    font: 8pt Plex, sans-serif; color: #555 } }
body { margin: 0; font: 9.5pt/1.55 Plex, "Droid Sans Fallback", "DejaVu Sans", sans-serif;
  color: #1c1c1c; overflow-wrap: anywhere }
p, h1, dl, dd { margin: 0 }
b, th, h1 { font-weight: 600 }
.lines { white-space: pre-line }
.head { display: flex; justify-content: space-between; gap: 10mm;
  padding-bottom: 4mm; border-bottom: 1pt solid #1c1c1c }
.head img { max-width: 50mm; max-height: 20mm; display: block; margin-bottom: 2mm }
.seller b { font-size: 11pt }
h1 { font-size: 19pt; line-height: 1.4; text-align: right }
.facts { display: grid; grid-template-columns: auto auto; column-gap: 4mm; margin-left: auto;
  width: 72mm }
.facts dt { color: #555 }
.facts dd { text-align: right }
.running { string-set: code content() }
.word { string-set: page content(); display: block; height: 0; overflow: hidden }
.running { display: block; height: 0; overflow: hidden }
.buyer { margin: 4mm 0 }
.small { color: #555 }
table { width: 100%; border-collapse: collapse; table-layout: fixed }
thead { display: table-header-group }
th { white-space: nowrap; text-align: left; border-bottom: .75pt solid #1c1c1c; padding: 1.5mm }
td { vertical-align: top; border-bottom: .4pt solid #bbb; padding: 1.5mm 1.5mm }
tr { break-inside: avoid }
.n { text-align: right; white-space: nowrap }
.no { width: 9mm } .unit { width: 14mm } .discount { width: 14mm }
.choose { margin-top: 3mm }
.end { break-inside: avoid }
.sums { margin: 3mm 0 0 auto; width: 85mm }
.sums td { border: 0; padding: .7mm 1.5mm }
.sums .gross td { border-top: .75pt solid #1c1c1c; font-weight: 600; font-size: 11pt }
.terms { margin-top: 5mm; display: grid; grid-template-columns: 38mm 1fr; row-gap: 1mm }
.terms dt { color: #555 }
.signs { break-inside: avoid; display: flex; justify-content: space-between; gap: 20mm;
  margin-top: 18mm }
.signs div { flex: 1; border-top: .5pt solid #1c1c1c; padding-top: 1.5mm; text-align: center }
.draft { position: fixed; top: 105mm; left: 0; right: 0; text-align: center; z-index: -1;
  font-size: 70pt; font-weight: 600; color: #e4e4e4; transform: rotate(-30deg) }
"""


@dataclass(frozen=True)
class Offer:
    """One quantity of a line."""

    quantity: Decimal
    price: Decimal | None
    amount: Decimal | None


@dataclass(frozen=True)
class Line:
    description: str
    unit_name: str
    discount: Decimal
    offers: Sequence[Offer]
    part_no: str | None = None
    lot: str | None = None
    day: date | None = None  # when it is delivered, if not all on the same day


@dataclass(frozen=True)
class Content:
    number: int | None  # the version, if there are several
    is_draft: bool
    language: str
    currency: str
    tax_rate: Decimal
    discount: Decimal
    dated: date
    valid_until: date | None
    payment_days: int | None
    payment_from: str
    contact_name: str | None
    delivery: str | None
    notes: str | None
    lines: Sequence[Line]
    sums: sales.Sums | None
    kind: Literal["quotation", "confirmation", "purchase", "delivery_note"] = "quotation"
    is_canceled: bool = False
    quotation: str | None = None  # that it follows
    order: str | None = None  # the same
    reference: str | None = None  # how the other side calls it
    deliver_on: date | None = None
    ship_to: str | None = None
    fees: Decimal = Decimal(0)  # on top of the sums


def address(
    *lines: str | None,
    district: str | None,
    province: str | None,
    postcode: str | None,
    country: str,
) -> str | None:
    """In a few lines; a country alone is none."""
    places = ", ".join(filter(None, (district, " ".join(filter(None, [province, postcode])))))
    known = [line for line in (*lines, places) if line]
    if not known:
        return None
    return "\n".join(known if country == "TH" else [*known, country])


def kept_names(
    manager_id: uuid.UUID | None, manager_name: str | None, units: Mapping[uuid.UUID, str]
) -> dict[str, Any]:
    """What an order that is given out says and may be renamed later, as JSON."""
    manager = {"id": str(manager_id), "name": manager_name} if manager_id else None
    return {"manager": manager, "units": {str(one): name for one, name in units.items()}}


def manager_in(kept: Mapping[str, Any], now: uuid.UUID | None, name: str | None) -> str | None:
    """Who is responsible: as it was, unless somebody else is since. Of a member who was removed
    the order knows nothing any more."""
    was = kept["manager"]
    return was["name"] if was and (now is None or str(now) == was["id"]) else name


def file_name(code: str, otherwise: str) -> str:
    """Without an ending; what somebody has made up as a number may not be fit for it."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", code).strip("-.") or otherwise


def _short_day(day: date, language: str) -> str:
    """29 Dec 2026, 29/12/2569"""
    if language == "th":
        return f"{day:%d/%m}/{day.year + 543}"
    return f"{day.day} {_MONTHS['en'].split()[day.month - 1][:3]} {day.year}"


def day_in_words(day: date, language: str) -> str:
    """29 December 2026, in Thai with the year of the Buddhist era."""
    year = day.year + 543 if language == "th" else day.year
    return f"{day.day} {_MONTHS[language].split()[day.month - 1]} {year}"


def name_in(language: str, *names: str | None) -> str:
    """The first in the script of the language, else the first of all."""
    known = [name for name in names if name]
    fitting = [name for name in known if bool(_THAI.search(name)) == (language == "th")]
    return (fitting or known or [""])[0]


def _money(value: Decimal | None, decimals: int) -> str:
    """At least so many decimals: 1,250.00 and 0.1234"""
    if value is None:
        return "–"
    whole, _, part = plain(value).partition(".")
    part = part.ljust(decimals, "0")
    return f"{int(whole):,}" + (f".{part}" if part else "")


def _branch(texts: Mapping[str, str], code: str | None) -> str:
    if not code:
        return ""
    return texts["head_office"] if code == "00000" else texts["branch"].format(n=code)


def _tax_id(texts: Mapping[str, str], party: Mapping[str, Any]) -> str:
    if not party.get("tax_id"):
        return ""
    branch = _branch(texts, party.get("branch_code"))
    return f"{texts['tax_id']} {party['tax_id']}" + (f" ({branch})" if branch else "")


def _paragraphs(lines: Sequence[str | None]) -> str:
    return "".join(f'<p class="lines">{escape(line)}</p>' for line in lines if line)


def _list(rows: Sequence[tuple[str, str | None]]) -> str:
    return "".join(
        f'<dt>{escape(name)}</dt><dd class="lines">{escape(value)}</dd>'
        for name, value in rows
        if value
    )


def body(content: Content, kept: Mapping[str, Any], logo: str | None) -> str:
    """`kept`: number, manager, what both sides are called (`buyer` is the other one), and the
    title if there is one; `logo` as an address."""
    language, texts = content.language, _TEXTS[content.language]
    seller, buyer = kept["seller"], kept["buyer"]
    first, second = ("th", "en") if language == "th" else ("en", "th")
    seller_name = seller[f"name_{first}"] or seller[f"name_{second}"] or seller["company"]
    others = (f"address_{first}", f"address_{second}")
    reach = [f"{texts['phone']} {seller['phone']}" if seller["phone"] else None]
    reach += [seller["email"], seller["website"]]
    picture = f'<img src="{escape(logo)}" alt="">' if logo else ""
    code = kept["code"]
    facts: list[tuple[str, str | None]] = [(texts["number"], code)]
    if content.number is not None:
        code += f" · {texts['version']} {content.number}"
        facts.append((texts["version"], str(content.number)))
    facts.append((texts["date"], day_in_words(content.dated, language)))
    if content.valid_until:
        facts.append((texts["valid"], day_in_words(content.valid_until, language)))
    facts += [
        (texts["order"], content.order),
        (texts["quotation"], content.quotation),
        (texts["reference"], content.reference),
    ]
    if content.deliver_on:
        facts.append((texts["deliver_on"], day_in_words(content.deliver_on, language)))
    head = (
        f'<span class="running">{escape(code)}</span>'
        f'<span class="word">{escape(texts["page"])}</span>'
        f'<div class="head"><div class="seller">{picture}<b>{escape(seller_name)}</b>'
        + _paragraphs(
            [
                next((seller[one] for one in others if seller[one]), None),
                _tax_id(texts, seller),
                " · ".join(one for one in reach if one),
            ]
        )
        + f"</div><div><h1>{escape(texts[content.kind])}</h1>"
        f'<dl class="facts">{_list(facts)}</dl></div></div>'
    )
    attention, title = content.contact_name, kept.get("title")
    partner = _KINDS[content.kind][0]
    to = (
        f'<div class="buyer"><span class="small">{escape(texts[partner])}</span>'
        f"<p><b>{escape(name_in(language, buyer['name'], buyer['other_name']))}</b></p>"
        + _paragraphs(
            [
                buyer["address"],
                _tax_id(texts, buyer),
                f"{texts['attention']}: {attention}" if attention else None,
                f"{texts['subject']}: {title}" if title else None,
            ]
        )
        + "</div>"
    )
    across = "draft" if content.is_draft else "canceled" if content.is_canceled else None
    mark = f'<div class="draft">{escape(texts[across])}</div>' if across else ""
    return mark + head + to + _table(content, texts) + _end(content, texts, kept)


def _table(content: Content, texts: Mapping[str, str]) -> str:
    decimals = sales.decimals_of(content.currency)
    discounts = any(line.discount for line in content.lines)
    days = any(line.day for line in content.lines)
    titles = [("no", ""), ("description", "")]
    titles += [("day", "")] if days else []
    titles += [("quantity", "n"), ("unit", "")]
    priced = content.kind != "delivery_note"
    if priced:
        titles += [("price", "n"), *([("discount", "n")] if discounts else []), ("amount", "n")]
    offers = [offer for line in content.lines for offer in line.offers]
    widths = {
        "quantity": _width([_money(one.quantity, 0) for one in offers], 15),
        "price": _width([_money(one.price, decimals) for one in offers], 23),
        "amount": _width([_money(one.amount, decimals) for one in offers], 29),
        "day": 24,
    }

    def title(name: str, kind: str) -> str:
        wide = f' style="width: {widths[name]}mm"' if name in widths else ""
        currency = f" ({content.currency})" if name == "amount" else ""
        return f'<th class="{name} {kind}"{wide}>{escape(texts[name])}{currency}</th>'

    head = "".join(title(name, kind) for name, kind in titles)
    rows: list[str] = []
    for number, line in enumerate(content.lines, 1):
        for n, offer in enumerate(line.offers):
            first = n == 0
            said = escape(line.description)
            if line.lot:
                lot = escape(texts["lot"].format(n=line.lot))
                said += f'<br><span class="small">{lot}</span>'
            if line.part_no:
                part_no = escape(texts["part_no"].format(n=line.part_no))
                said += f'<br><span class="small">{part_no}</span>'
            cells = [
                f"<td>{number if first else ''}</td>",
                f'<td class="lines">{said if first else ""}</td>',
            ]
            if days:
                day = _short_day(line.day, content.language) if line.day else "–"
                cells.append(f"<td>{day}</td>")
            cells += [
                f'<td class="n">{_money(offer.quantity, 0)}</td>',
                f"<td>{escape(line.unit_name)}</td>",
            ]
            if priced:
                cells.append(f'<td class="n">{_money(offer.price, decimals)}</td>')
                if discounts:
                    off = f"{plain(line.discount)}%" if line.discount else "–"
                    cells.append(f'<td class="n">{off}</td>')
                cells.append(f'<td class="n">{_money(offer.amount, decimals)}</td>')
            rows.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def _width(figures: Sequence[str], least: int) -> int:
    """Millimetres for the longest of them; a figure is not wider than 2 mm in this size."""
    return min(max([least, *(len(one) * 2 + 1 for one in figures)]), 45)


def _end(content: Content, texts: Mapping[str, str], kept: Mapping[str, Any]) -> str:
    decimals = sales.decimals_of(content.currency)
    sums, discount, tax = content.sums, plain(content.discount), plain(content.tax_rate)
    if sums is not None:
        rows = [(texts["sum"], sums.lines_total)]
        if sums.discount:
            rows += [(texts["discount_of"].format(n=discount), -sums.discount)]
            rows += [(texts["net"], sums.net)]
        rows += [(texts["tax_of"].format(n=tax), sums.tax)]
        if content.fees:
            rows += [(texts["fees"], content.fees)]
        shown = "".join(
            f'<tr><td>{escape(name)}</td><td class="n">'
            f"{'−' if value < 0 else ''}{_money(abs(value), decimals)}</td></tr>"
            for name, value in rows
        )
        gross = f"{_money(sums.gross + content.fees, decimals)} {content.currency}"
        total = (
            f'<table class="sums">{shown}<tr class="gross"><td>{escape(texts["gross"])}</td>'
            f'<td class="n">{gross}</td></tr></table>'
        )
    elif any(len(line.offers) > 1 for line in content.lines):
        said = [texts["choose"].format(n=tax)]
        if content.discount:
            said.append(texts["choose_discount"].format(n=discount))
        total = f'<p class="choose">{escape(" ".join(said))}</p>'
    else:
        total = ""  # a draft that has not all prices yet
    payment = None
    if content.payment_days is not None:
        at_once = content.payment_days == 0 and content.payment_from == "invoice_date"
        name = "at_once" if at_once else content.payment_from
        payment = texts[name].format(n=content.payment_days)
    terms = _list(
        [
            (texts["payment"], payment),
            (texts["ship_to"], content.ship_to),
            (texts["delivery"], content.delivery),
            (texts["notes"], content.notes),
        ]
    )
    _, ours, theirs = _KINDS[content.kind]
    manager = f"<br>{escape(kept['manager'])}" if kept["manager"] else ""
    blank = f'<br><span class="small">{escape(texts["signed_on"])} ____ / ____ / ________</span>'
    return (
        f'<div class="end">{total}</div><dl class="terms">{terms}</dl>'
        f'<div class="signs"><div>{escape(texts[ours])}{manager}{blank}</div>'
        f"<div>{escape(texts[theirs])}{blank}</div></div>"
    )
