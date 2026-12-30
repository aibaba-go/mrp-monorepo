import type { TextKey } from "../../i18n";

/** For the action log. */
export const PRODUCTION_LOG_FIELDS: Record<string, TextKey> = {
  code: "vendor.code",
  product: "production.product",
  bom: "log.kind.bom",
  quantity: "production.quantity",
  made_quantity: "production.made",
  starts_on: "production.startsOn",
  due_on: "production.dueOn",
  manager: "customer.manager",
  notes: "production.notes",
  parts: "production.parts",
  goods: "production.goods",
  status: "status",
};
