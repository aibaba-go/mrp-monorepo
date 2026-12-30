import type { components } from "@mrp/api-client";

import { filled, textOrNull } from "../../components/partyValues";
import { plainNumber } from "../../components/quantities";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
/** `deleted`: like other records; an order is canceled instead. */
export type Production = Schemas["ManufacturingOrderDetails"] & { deleted: boolean };
export type ProductionInList = Schemas["ManufacturingOrderInList"];
export type ProductionPart = Schemas["ManufacturingPart"];
export type PlannedOrder = Schemas["PlannedOrder"];
type PartsState = NonNullable<ProductionInList["parts_state"]>;

export const PRODUCTION_STATUSES: Record<ProductionInList["status"], TextKey> = {
  new: "production.status.new",
  in_progress: "production.status.in_progress",
  done: "production.status.done",
  canceled: "production.status.canceled",
};
/** BR-MFG-017 */
export const PARTS_STATES: Record<PartsState, TextKey> = {
  missing: "production.parts.missing",
  delayed: "production.parts.delayed",
  expected: "production.parts.expected",
  ready: "production.parts.ready",
  owed: "production.parts.owed",
};
export const PARTS_TONES = {
  missing: "warning",
  delayed: "warning",
  expected: "neutral",
  ready: "success",
  owed: "warning",
} as const satisfies Record<PartsState, string>;

const TEXTS = ["code", "quantity", "due_on", "starts_on", "notes"] as const;

/** What the form of an order holds: empty fields are "". */
export interface ProductionValues extends Record<(typeof TEXTS)[number], string> {
  manager_id?: string | null;
}

export const productionValues = (order: Production): ProductionValues => ({
  ...filled(TEXTS, (name) => order[name]),
  manager_id: order.manager_id,
});

/** As the server takes them. */
export function cleanProduction(values: Partial<ProductionValues>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "manager_id") return value ?? null;
    if (name === "quantity") return plainNumber(value as string);
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

export const PRODUCTION_FIELDS = {
  code: "vendor.code",
  quantity: "production.quantity",
  due_on: "production.dueOn",
  starts_on: "production.startsOn",
  manager_id: "customer.manager",
  notes: "production.notes",
} satisfies Record<keyof ProductionValues, TextKey>;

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
