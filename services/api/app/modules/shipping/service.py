"""What other modules and `main.py` may use of this one."""

from app.modules.shipping.shipments import KIND, names_of, open_of_order

__all__ = ["KIND", "names_of", "open_of_order"]
