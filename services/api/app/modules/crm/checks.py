"""What has to agree for customer orders and the goods that are booked for them (INV-07,
BR-SAL-008)."""

ORDERS = """
WITH booked AS (
  SELECT b.line_id, sum(b.quantity) AS wanted,
    coalesce(sum(b.quantity) FILTER (WHERE b.lot_id IS NOT NULL), 0) AS quantity,
    coalesce(sum(b.quantity) FILTER (WHERE lot.id IS NOT NULL AND lot.expected_quantity IS NULL), 0)
      AS there
  FROM mrp.booking b LEFT JOIN mrp.lot ON lot.id = b.lot_id GROUP BY 1
), goods AS (
  SELECT l.order_id, bool_and(l.quantity <= coalesce(b.quantity, 0)) AS booked,
    bool_and(l.quantity <= coalesce(b.there, 0)) AS ready
  FROM mrp.customer_order_line l
  JOIN mrp.item i ON i.id = l.item_id AND i.is_stocked
  LEFT JOIN booked b ON b.line_id = l.id GROUP BY 1
), wrong AS (
  SELECT 'order_booked' AS "check", l.order_id AS id, l.quantity AS expected, b.wanted AS found
    FROM mrp.customer_order_line l JOIN booked b ON b.line_id = l.id WHERE b.wanted > l.quantity
  UNION ALL
  SELECT DISTINCT 'order_item', b.order_id, NULL::numeric, NULL::numeric
    FROM mrp.booking b LEFT JOIN mrp.customer_order_line l
      ON l.id = b.line_id AND l.item_id = b.item_id AND l.order_id = b.order_id
    WHERE l.id IS NULL
  UNION ALL
  SELECT 'order_status', o.id, NULL, NULL
    FROM mrp.customer_order o LEFT JOIN goods g ON g.order_id = o.id
    WHERE o.status = 'confirmed' AND (o.goods_booked, o.goods_ready)
      <> (coalesce(g.booked, false), coalesce(g.ready, false))
  UNION ALL
  SELECT 'order_released', o.id, NULL, NULL FROM mrp.customer_order o
    WHERE o.status <> 'confirmed' AND (o.goods_booked OR o.goods_ready
      OR EXISTS (SELECT FROM mrp.booking b WHERE b.order_id = o.id))
)
SELECT "check", 'customer_order', o.id, o.code,
  trim_scale(expected)::text, trim_scale(found)::text
FROM wrong JOIN mrp.customer_order o ON o.id = wrong.id ORDER BY o.code, "check"
"""
