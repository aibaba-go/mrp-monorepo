import type { components } from "@mrp/api-client";

import { filled, numberOrNull, textOrNull, type Currency } from "../../components/partyValues";
import { plainNumber } from "../../components/quantities";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Quotation = Schemas["QuotationDetails"];
export type QuotationInList = Schemas["QuotationInList"];
export type QuotationContent = Schemas["QuotationContent"];
export type QuotationLine = Quotation["lines"][number];
export type Calculation = Schemas["QuotationCalculation"];
export type QuotationStatus = Quotation["status"];

export const QUOTATION_STATUSES: Record<QuotationStatus, TextKey> = {
  draft: "quotation.status.draft",
  sent: "quotation.status.sent",
  accepted: "quotation.status.accepted",
  rejected: "quotation.status.rejected",
  replaced: "quotation.status.replaced",
};

const TEXTS = [
  "code",
  "title",
  "tax_rate",
  "discount",
  "valid_until",
  "payment_days",
  "contact_name",
  "delivery",
  "notes",
] as const;

export interface PriceValues {
  quantity: string;
  /** "" while nobody has decided */
  price: string;
}
export interface OfferValues {
  description: string;
  item_id?: string | null;
  unit_id?: string;
  discount: string;
  prices: PriceValues[];
}

/** What the form of a draft holds: empty fields are "". */
export interface QuotationValues extends Record<(typeof TEXTS)[number], string> {
  manager_id?: string | null;
  currency: Currency;
  language: Quotation["language"];
  payment_from: Quotation["payment_from"];
  lines: OfferValues[];
}

export const newOffer = (unit_id?: string): OfferValues => ({
  description: "",
  unit_id,
  discount: "0",
  prices: [{ quantity: "", price: "" }],
});

export function quotationValues(quotation: Quotation): QuotationValues {
  const { manager_id, currency, language, payment_from, lines } = quotation;
  return {
    ...filled(TEXTS, (name) => quotation[name]),
    ...{ manager_id, currency, language, payment_from },
    lines: lines.map(({ description, item_id, unit_id, discount, prices }) => ({
      ...{ description, item_id, unit_id, discount },
      prices: prices.map(({ quantity, price }) => ({ quantity, price: price ?? "" })),
    })),
  };
}

const cleanLine = ({ description, item_id, unit_id, discount, prices }: OfferValues) => ({
  description: description.trim(),
  item_id: item_id ?? null,
  unit_id: unit_id ?? null,
  discount: plainNumber(discount) || "0",
  prices: prices
    .map(({ quantity, price }) => ({
      quantity: plainNumber(quantity),
      price: plainNumber(price) || null,
    }))
    // as the server keeps them, so that another order alone is no change
    .sort((a, b) => Number(a.quantity) - Number(b.quantity)),
});

/** As the server takes them. */
export function cleanQuotation(values: Partial<QuotationValues>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "lines") return (value as OfferValues[]).map(cleanLine);
    if (name === "manager_id") return value ?? null;
    if (name === "payment_days") return numberOrNull(value as string);
    if (name === "tax_rate" || name === "discount") return plainNumber(value as string) || "0";
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const QUOTATION_FIELDS = {
  code: "vendor.code",
  title: "inquiry.title",
  manager_id: "customer.manager",
  currency: "vendor.currency",
  language: "customer.language",
  tax_rate: "quotation.taxRate",
  discount: "quotation.discount",
  valid_until: "quotation.validUntil",
  payment_days: "vendor.paymentDays",
  payment_from: "vendor.paymentFrom",
  contact_name: "inquiry.contact",
  delivery: "quotation.delivery",
  notes: "quotation.notes",
  lines: "quotation.lines",
} satisfies Record<keyof QuotationValues, TextKey>;
/** Those that the action log names in another way for other kinds of records, or not at all. */
export const QUOTATION_LOG_FIELDS = {
  title: "inquiry.title",
  customer: "customer",
  inquiry: "inquiry",
  tax_rate: "quotation.taxRate",
  discount: "quotation.discount",
  valid_until: "quotation.validUntil",
  contact_name: "inquiry.contact",
  delivery: "quotation.delivery",
  notes: "quotation.notes",
  reject_reason: "quotation.rejectReason",
  lines: "quotation.lines",
  accepted: "quotation.acceptedQuantities",
} satisfies Record<string, TextKey>;
