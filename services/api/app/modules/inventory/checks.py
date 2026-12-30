"""What has to agree for lots, their ledger and their bookings (INV-02 to 05, 07). One statement
sees one moment, so nobody has to wait for it."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import checks

_LOTS = text("""
WITH moved AS (
  SELECT lot_id, sum(quantity) AS quantity, sum(value) AS value FROM mrp.stock_move GROUP BY 1
), gone AS (
  SELECT lot_id, sum(quantity) AS quantity FROM (
    SELECT lot_id, quantity FROM mrp.write_off WHERE status = 'valid'
    UNION ALL SELECT lot_id, quantity FROM mrp.lot_use) AS out GROUP BY 1
), booked AS (
  SELECT lot_id, sum(quantity) AS quantity FROM mrp.booking WHERE lot_id IS NOT NULL GROUP BY 1
), state AS (
  SELECT lot.id, lot.code, lot.remaining_value, lot.quantity_consumed,
    CASE lot.status WHEN 'canceled' THEN 0 ELSE lot.quantity - lot.quantity_consumed END
      AS remaining,
    CASE lot.status WHEN 'canceled' THEN 0
      ELSE coalesce(lot.expected_quantity, lot.quantity - lot.quantity_consumed) END AS bookable,
    coalesce(moved.quantity, 0) AS moved, coalesce(moved.value, 0) AS moved_value,
    coalesce(gone.quantity, 0) AS gone, coalesce(booked.quantity, 0) AS booked
  FROM mrp.lot
  LEFT JOIN moved ON moved.lot_id = lot.id
  LEFT JOIN gone ON gone.lot_id = lot.id
  LEFT JOIN booked ON booked.lot_id = lot.id
), wrong AS (
  SELECT 'lot_quantity' AS "check", id, code, moved AS expected, remaining AS found
    FROM state WHERE moved <> remaining
  UNION ALL
  SELECT 'lot_value', id, code, moved_value, remaining_value
    FROM state WHERE moved_value <> remaining_value
  UNION ALL
  SELECT 'lot_consumed', id, code, gone, quantity_consumed
    FROM state WHERE gone <> quantity_consumed
  UNION ALL
  SELECT 'lot_booked', id, code, bookable, booked FROM state WHERE booked > bookable
  UNION ALL
  SELECT DISTINCT 'lot_item', lot.id, lot.code, NULL::numeric, NULL::numeric
    FROM mrp.booking b JOIN mrp.lot ON lot.id = b.lot_id WHERE lot.item_id <> b.item_id
)
SELECT "check", 'lot', id, code, expected, found FROM wrong ORDER BY code, "check"
""")


async def differences(db: AsyncSession) -> list[checks.Difference]:
    return await checks.differences(db, _LOTS)
