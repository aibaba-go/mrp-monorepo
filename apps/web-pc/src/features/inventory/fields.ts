import { call, type components } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import type { TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";

type Schemas = components["schemas"];
export type Lot = Schemas["LotDetails"];
export type LotRow = Schemas["LotSummary"];
export type Location = Schemas["LocationDetails"];
export type LotBooking = components["schemas"]["LotBooking"];
export type Move = Schemas["StockMoveDetails"];
export type WriteOff = Schemas["WriteOffDetails"];

export const CURRENCY = "THB";

export const LOT_STATES = {
  there: "lot.state.there",
  expected: "lot.state.expected",
  used_up: "lot.state.used_up",
  canceled: "lot.state.canceled",
} as const satisfies Record<string, TextKey>;
export const LOT_SOURCES = {
  manual: "lot.source.manual",
  count: "lot.source.count",
  purchase: "lot.source.purchase",
  production: "lot.source.production",
} as const satisfies Record<LotRow["source"], TextKey>;
export const OFF_KINDS = {
  damaged: "off.kind.damaged",
  lost: "off.kind.lost",
  sample: "off.kind.sample",
  internal: "off.kind.internal",
  count: "off.kind.count",
  other: "off.kind.other",
} as const satisfies Record<WriteOff["kind"], TextKey>;
export const OFF_STATES = {
  valid: "off.status.valid",
  canceled: "off.status.canceled",
} as const satisfies Record<WriteOff["status"], TextKey>;
export const REASONS = {
  manual: "move.reason.manual",
  count: "move.reason.count",
  cancel: "move.reason.cancel",
  write_off: "move.reason.write_off",
  undo: "move.reason.undo",
  relocation: "move.reason.relocation",
  revaluation: "move.reason.revaluation",
  purchase: "move.reason.purchase",
  production: "move.reason.production",
  consumption: "move.reason.consumption",
  shipment: "move.reason.shipment",
} as const satisfies Record<Move["reason"], TextKey>;

/** Where the orders that book goods are, and who may see them. */
export const ORDER_PAGES = {
  customer_order: { page: "customer-orders", needs: "customer_orders:read" },
  manufacturing_order: { page: "manufacturing-orders", needs: "manufacturing_orders:read" },
} as const satisfies Record<LotBooking["order_kind"], { page: string; needs: string }>;

/** For the action log. */
export const STOCK_LOG_FIELDS: Record<string, TextKey> = {
  item: "log.kind.item",
  quantity: "stock.quantity",
  location: "location",
  unit_cost: "lot.cost",
  lot: "lot",
  note: "off.note",
  split_from: "lot.splitFrom",
  split_into: "lot.splitInto",
};

/** Every query whose answer depends on the stock begins with this. */
export const STOCK = "stock";

export function useLocations() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key(STOCK, "locations"),
    queryFn: () => call(api.GET("/api/v1/locations")),
  });
}

/** `counted` − `onHand`, digit by digit; undefined while one of them is no number. */
export function difference(counted?: string, onHand?: string): string | undefined {
  const units = (text?: string) => {
    const found = /^([0-9]{1,14})(?:\.([0-9]{1,4}))?$/.exec((text ?? "").trim());
    return found ? BigInt(found[1]! + (found[2] ?? "").padEnd(4, "0")) : undefined;
  };
  const [a, b] = [units(counted), units(onHand)];
  if (a === undefined || b === undefined) return undefined;
  const size = a > b ? a - b : b - a;
  const digits = String(size).padStart(5, "0");
  const text = `${digits.slice(0, -4)}.${digits.slice(-4)}`.replace(/\.?0+$/, "");
  return a < b ? `-${text}` : text;
}
