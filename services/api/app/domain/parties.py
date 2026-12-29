"""Rules of customers and vendors without a database (FR-VEN-02)."""


def thai_tax_id_fits(text: str) -> bool:
    """13 digits, of which the last one checks the others."""
    if len(text) != 13 or not (text.isascii() and text.isdigit()):
        return False
    *digits, check = map(int, text)
    weighted = sum(digit * (13 - n) for n, digit in enumerate(digits))
    return (11 - weighted % 11) % 10 == check
