import type { components } from "@mrp/api-client";

import { filled, numberOrNull, textOrNull, type Currency } from "../../components/partyValues";
import { plainNumber } from "../../components/quantities";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Order = Schemas["CustomerOrderDetails"];
export type OrderInList = Schemas["CustomerOrderInList"];
export type OrderLine = Order["lines"][number];

export const ORDER_STATUSES: Record<Order["status"], TextKey> = {
  draft: "order.status.draft",
  confirmed: "order.status.confirmed",
  preparing: "order.status.preparing",
  ready: "order.status.ready",
  shipped: "order.status.shipped",
  closed: "order.status.closed",
  canceled: "order.status.canceled",
};

/** What is booked for a line (BR-SAL-007). */
export const LINE_GOODS: Record<NonNullable<OrderLine["goods"]>, TextKey> = {
  not_booked: "order.goods.not_booked",
  missing: "order.goods.missing",
  delayed: "order.goods.delayed",
  possibly_delayed: "order.goods.possibly_delayed",
  expected: "order.goods.expected",
  ready: "order.goods.ready",
  shipped: "order.goods.shipped",
};

const TEXTS = [
  "code",
  "customer_reference",
  "contact_name",
  "tax_rate",
  "discount",
  "deliver_on",
  "delivery_terms",
  "shipping_address",
  "payment_days",
  "notes",
  "internal_notes",
] as const;

export interface OrderLineValues {
  /** Of a line that the server knows. */
  id?: string;
  description: string;
  item_id?: string | null;
  unit_id?: string;
  quantity: string;
  /** "" while nobody has decided */
  price: string;
  discount: string;
  deliver_on: string;
}

/** What the form of an order holds: empty fields are "". */
export interface OrderValues extends Record<(typeof TEXTS)[number], string> {
  manager_id?: string | null;
  currency: Currency;
  language: Order["language"];
  payment_from: Order["payment_from"];
  lines: OrderLineValues[];
}

export const newOrderLine = (unit_id?: string): OrderLineValues => ({
  ...{ description: "", unit_id, quantity: "", price: "", discount: "0", deliver_on: "" },
});

export function orderValues(order: Order): OrderValues {
  const { manager_id, currency, language, payment_from, lines } = order;
  return {
    ...filled(TEXTS, (name) => order[name]),
    ...{ manager_id, currency, language, payment_from },
    lines: lines.map((line) => ({
      ...{ id: line.id, description: line.description, item_id: line.item_id },
      ...{ unit_id: line.unit_id, quantity: line.quantity, discount: line.discount },
      ...{ price: line.price ?? "", deliver_on: line.deliver_on ?? "" },
    })),
  };
}

const cleanLine = (line: OrderLineValues) => ({
  id: line.id ?? null,
  description: line.description.trim(),
  item_id: line.item_id ?? null,
  unit_id: line.unit_id ?? null,
  quantity: plainNumber(line.quantity),
  price: plainNumber(line.price) || null,
  discount: plainNumber(line.discount) || "0",
  deliver_on: line.deliver_on || null,
});

/** As the server takes them. */
export function cleanOrder(values: Partial<OrderValues>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "lines") return (value as OrderLineValues[]).map(cleanLine);
    if (name === "manager_id") return value ?? null;
    if (name === "payment_days") return numberOrNull(value as string);
    if (name === "tax_rate" || name === "discount") return plainNumber(value as string) || "0";
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const ORDER_FIELDS = {
  code: "vendor.code",
  customer_reference: "order.reference",
  manager_id: "customer.manager",
  contact_name: "inquiry.contact",
  currency: "vendor.currency",
  language: "customer.language",
  tax_rate: "quotation.taxRate",
  discount: "quotation.discount",
  deliver_on: "order.deliverOn",
  delivery_terms: "order.deliveryTerms",
  shipping_address: "order.shippingAddress",
  payment_days: "vendor.paymentDays",
  payment_from: "vendor.paymentFrom",
  notes: "quotation.notes",
  internal_notes: "order.internalNotes",
  lines: "order.lines",
} satisfies Record<keyof OrderValues, TextKey>;
export const ORDER_LOG_FIELDS: Record<string, TextKey> = {
  ...ORDER_FIELDS,
  status: "customer.status",
  customer: "customer",
  quotation: "quotation",
  manager: "customer.manager",
  prices: "order.prices",
  goods: "order.goods",
  shipped: "order.shipped",
};
