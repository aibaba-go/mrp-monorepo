import type { components } from "@mrp/api-client";

import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Vendor = Schemas["VendorDetails"];
export type Term = Schemas["Term"];
export type Currency = Vendor["currency"];
type Contact = Record<"name" | "job_title" | "phone" | "email", string>;

const ALL_CURRENCIES: Record<Currency, true> = {
  ...{ THB: true, USD: true, EUR: true, CNY: true, JPY: true },
  ...{ SGD: true, MYR: true, HKD: true, GBP: true, AUD: true },
};
export const CURRENCIES = Object.keys(ALL_CURRENCIES) as Currency[];

const TEXTS = [
  "code",
  "name",
  "other_name",
  "tax_id",
  "branch_code",
  "phone",
  "email",
  "website",
  "address_line1",
  "address_line2",
  "district",
  "province",
  "postcode",
  "notes",
] as const;
const DAYS = ["lead_time_days", "payment_days"] as const;

/** What the form of a vendor holds: empty fields are "". */
export interface Values extends Record<(typeof TEXTS)[number] | (typeof DAYS)[number], string> {
  country: string;
  currency: Currency;
  payment_from: Vendor["payment_from"];
  contacts: Contact[];
}

const filled = <N extends string>(names: readonly N[], of: (name: N) => unknown) =>
  Object.fromEntries(names.map((name) => [name, String(of(name) ?? "")])) as Record<N, string>;

export const EMPTY: Values = {
  ...filled([...TEXTS, ...DAYS], () => ""),
  country: "TH",
  currency: "THB",
  payment_from: "invoice_date",
  contacts: [],
};
const CONTACT = ["name", "job_title", "phone", "email"] as const;

export function valuesOf(vendor: Vendor): Values {
  const { country, currency, payment_from, contacts } = vendor;
  return {
    ...filled([...TEXTS, ...DAYS], (name) => vendor[name]),
    ...{ country, currency, payment_from },
    contacts: contacts.map((contact) => filled(CONTACT, (name) => contact[name])),
  };
}

export const textOrNull = (value?: string) => value?.trim() || null;
export const numberOrNull = (value?: string) => (value?.trim() ? Number(value) : null);

/** As the server takes them. */
export function clean(values: Partial<Values>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "contacts")
      return (value as Contact[]).map((contact) =>
        Object.fromEntries(CONTACT.map((field) => [field, textOrNull(contact[field])])),
      );
    if (name === "lead_time_days" || name === "payment_days") return numberOrNull(value as string);
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const VENDOR_FIELDS = {
  code: "vendor.code",
  name: "vendor.name",
  other_name: "vendor.otherName",
  country: "vendor.country",
  tax_id: "vendor.taxId",
  branch_code: "vendor.branch",
  phone: "vendor.phone",
  email: "email",
  website: "vendor.website",
  currency: "vendor.currency",
  lead_time_days: "vendor.leadTime",
  payment_days: "vendor.paymentDays",
  payment_from: "vendor.paymentFrom",
  address_line1: "vendor.address1",
  address_line2: "vendor.address2",
  district: "vendor.district",
  province: "vendor.province",
  postcode: "vendor.postcode",
  contacts: "vendor.contacts",
  notes: "vendor.notes",
} satisfies Record<keyof Values, TextKey>;

export const TERM_FIELDS = {
  priority: "term.priority",
  vendor_part_no: "term.partNo",
  price: "term.price",
  lead_time_days: "vendor.leadTime",
  min_quantity: "term.minimum",
  vendor_unit: "term.unit",
  conversion: "term.conversion",
  whole_units_only: "term.whole",
} satisfies Record<string, TextKey>;
