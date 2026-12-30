"""What has to agree for purchase orders and the goods that are expected (FR-PUR-03)."""

EXPECTED = """
WITH line AS (
  SELECT o.id AS order_id, o.code AS order_code, l.lot_id, l.received_at,
    round(l.quantity * l.conversion, 4) AS pieces, coalesce(l.expected_on, o.expected_on) AS day,
    o.status IN ('ordered', 'received') AND coalesce(i.is_stocked, false) AS has_lot
  FROM mrp.purchase_order_line l JOIN mrp.purchase_order o ON o.id = l.order_id
  LEFT JOIN mrp.item i ON i.id = l.item_id
), wrong AS (
  SELECT 'purchase_goods' AS "check", 'purchase_order' AS kind, line.order_id AS id,
    line.order_code AS code, line.pieces AS expected, lot.expected_quantity AS found
  FROM line LEFT JOIN mrp.lot ON lot.id = line.lot_id
  WHERE CASE WHEN NOT line.has_lot THEN line.received_at IS NULL AND line.lot_id IS NOT NULL
    WHEN line.received_at IS NULL THEN lot.expected_quantity IS DISTINCT FROM line.pieces
      OR lot.expected_on IS DISTINCT FROM line.day
    ELSE lot.id IS NULL OR lot.expected_quantity IS NOT NULL OR lot.status <> 'received' END
  UNION ALL
  SELECT 'purchase_lot', 'lot', lot.id, lot.code, 0, lot.expected_quantity
  FROM mrp.lot WHERE lot.expected_quantity IS NOT NULL AND NOT EXISTS (
    SELECT FROM mrp.purchase_order_line l WHERE l.lot_id = lot.id AND l.received_at IS NULL)
  UNION ALL
  SELECT 'purchase_status', 'purchase_order', o.id, o.code, NULL, NULL
  FROM mrp.purchase_order o WHERE o.status IN ('ordered', 'received')
    AND (o.status = 'received') IS DISTINCT FROM (SELECT bool_and(l.received_at IS NOT NULL)
      FROM mrp.purchase_order_line l WHERE l.order_id = o.id)
)
SELECT "check", kind, id, code, trim_scale(expected)::text, trim_scale(found)::text
FROM wrong ORDER BY code, "check"
"""
