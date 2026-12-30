"""What tables of customers and of vendors have in common (FR-COM-25)."""

from collections.abc import Mapping
from typing import Any

from app.core.importing import NOTHING, Column, Refused, Row, renamed, typed, values_of
from app.core.parties import CONTACT_FIELDS, Contact

COUNTRIES = {
    "thailand": "TH",
    "ไทย": "TH",
    "ประเทศไทย": "TH",
    "china": "CN",
    "จีน": "CN",
    "中国": "CN",
    "hong kong": "HK",
    "japan": "JP",
    "taiwan": "TW",
    "south korea": "KR",
    "singapore": "SG",
    "malaysia": "MY",
    "vietnam": "VN",
    "indonesia": "ID",
    "philippines": "PH",
    "laos": "LA",
    "cambodia": "KH",
    "myanmar": "MM",
    "india": "IN",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "italy": "IT",
    "united kingdom": "GB",
    "united states": "US",
    "usa": "US",
}
PAYMENT_FROM = {
    "invoice date": "invoice_date",
    "date of the invoice": "invoice_date",
    "0": "invoice_date",
    "end of month": "end_of_month",
    "end of the month of the invoice": "end_of_month",
    "10": "end_of_month",
}
PARTY_COLUMNS = (
    Column("code", ("Number", "Code", "รหัส")),
    Column("name", ("Name", "Company", "ชื่อ", "ชื่อบริษัท"), True),
    Column("other_name", ("Name in another language", "Other name")),
    Column("country", ("Country", "ประเทศ")),
    Column("tax_id", ("Tax ID", "VAT number", "Reg. No.", "เลขประจำตัวผู้เสียภาษี")),
    Column("branch_code", ("Branch", "สาขา")),
    Column("phone", ("Phone", "Telephone", "โทร", "โทรศัพท์")),
    Column("email", ("Email", "E-mail", "อีเมล")),
    Column("website", ("Website", "Web")),
    Column("currency", ("Currency", "สกุลเงิน")),
    Column("payment_days", ("Pay within", "Payment period", "Payment days", "เครดิต")),
    Column("payment_from", ("Counted from", "Payment period type")),
)
CONTACT_COLUMNS = (
    Column("contact_name", ("Contact name", "Contact", "ผู้ติดต่อ")),
    Column("contact_job_title", ("Contact position", "Position")),
    Column("contact_phone", ("Contact phone",)),
    Column("contact_email", ("Contact email",)),
)


def choices() -> dict[str, Mapping[str, str]]:
    # codes in small letters too: th, thb
    codes = {code.lower(): code for code in set(COUNTRIES.values())}
    money = ("THB", "USD", "EUR", "CNY", "JPY", "SGD", "MYR", "HKD", "GBP", "AUD")
    return {
        "country": COUNTRIES | codes,
        "currency": {one.lower(): one for one in money},
        "payment_from": PAYMENT_FROM,
    }


def contact_of(row: Row) -> dict[str, Any] | None:
    """The one person of a row."""
    cells = {name: row.cells.get(f"contact_{name}", "") for name in CONTACT_FIELDS}
    said = Row(row.line, {name: cell for name, cell in cells.items() if cell not in ("", NOTHING)})
    if not said.cells:
        return None
    try:
        return values_of(Contact(**typed(Contact, said)))
    except Refused as error:
        raise renamed(error, lambda name: f"contact_{name}") from None
