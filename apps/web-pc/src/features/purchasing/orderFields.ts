import type { components } from "@mrp/api-client";

import { filled, textOrNull, type Currency } from "../../components/partyValues";
import { plainNumber } from "../../components/quantities";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Purchase = Schemas["PurchaseOrderDetails"];
export type PurchaseInList = Schemas["PurchaseOrderInList"];
export type PurchaseLine = Purchase["lines"][number];

export const PURCHASE_STATUSES: Record<Purchase["status"], TextKey> = {
  new: "purchase.status.new",
  ordered: "purchase.status.ordered",
  received: "purchase.status.received",
  canceled: "purchase.status.canceled",
};

const TEXTS = [
  "code",
  "vendor_reference",
  "exchange_rate",
  "tax_rate",
  "discount",
  "fees",
  "expected_on",
  "notes",
  "internal_notes",
] as const;

export interface PurchaseLineValues {
  /** Of a line that the server knows. */
  id?: string;
  description: string;
  item_id?: string | null;
  unit_id?: string;
  vendor_part_no: string;
  quantity: string;
  vendor_unit: string;
  conversion: string;
  /** "" while nobody has decided */
  price: string;
  expected_on: string;
}

/** What the form of a purchase order holds: empty fields are "". */
export interface PurchaseValues extends Record<(typeof TEXTS)[number], string> {
  manager_id?: string | null;
  currency: Currency;
  lines: PurchaseLineValues[];
}

export const newPurchaseLine = (unit_id?: string): PurchaseLineValues => ({
  ...{ description: "", unit_id, vendor_part_no: "", quantity: "", vendor_unit: "" },
  ...{ conversion: "1", price: "", expected_on: "" },
});

export const purchaseValues = (order: Purchase): PurchaseValues => ({
  ...filled(TEXTS, (name) => order[name]),
  manager_id: order.manager_id,
  currency: order.currency,
  lines: order.lines.map((line) => ({
    ...{ id: line.id, description: line.description, item_id: line.item_id },
    ...{ unit_id: line.unit_id, quantity: line.quantity, conversion: line.conversion },
    ...{ vendor_part_no: line.vendor_part_no ?? "", vendor_unit: line.vendor_unit ?? "" },
    ...{ price: line.price ?? "", expected_on: line.expected_on ?? "" },
  })),
});

const cleanLine = (line: PurchaseLineValues) => ({
  id: line.id ?? null,
  description: line.description.trim(),
  item_id: line.item_id ?? null,
  unit_id: line.unit_id ?? null,
  vendor_part_no: textOrNull(line.vendor_part_no),
  quantity: plainNumber(line.quantity),
  vendor_unit: textOrNull(line.vendor_unit),
  // without a unit of the vendor there is nothing to convert
  conversion: textOrNull(line.vendor_unit) ? plainNumber(line.conversion) || "1" : "1",
  price: plainNumber(line.price) || null,
  expected_on: line.expected_on || null,
});

/** As the server takes them. */
export function cleanPurchase(values: Partial<PurchaseValues>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "lines") return (value as PurchaseLineValues[]).map(cleanLine);
    if (name === "manager_id") return value ?? null;
    if (name === "exchange_rate") return plainNumber(value as string) || null;
    if (["tax_rate", "discount", "fees"].includes(name)) return plainNumber(value as string) || "0";
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const PURCHASE_FIELDS = {
  code: "vendor.code",
  vendor_reference: "purchase.reference",
  manager_id: "customer.manager",
  currency: "vendor.currency",
  exchange_rate: "purchase.rate",
  tax_rate: "quotation.taxRate",
  discount: "quotation.discount",
  fees: "purchase.fees",
  expected_on: "purchase.expectedOn",
  notes: "purchase.notes",
  internal_notes: "order.internalNotes",
  lines: "order.lines",
} satisfies Record<keyof PurchaseValues, TextKey>;
export const PURCHASE_LOG_FIELDS: Record<string, TextKey> = {
  ...PURCHASE_FIELDS,
  status: "customer.status",
  vendor: "vendor",
  manager: "customer.manager",
  prices: "order.prices",
};
