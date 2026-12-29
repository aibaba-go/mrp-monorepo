import type { components } from "@mrp/api-client";

import {
  cleanContacts,
  contactValues,
  filled,
  numberOrNull,
  textOrNull,
  type ContactValues,
  type Currency,
} from "../../components/partyValues";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Customer = Schemas["CustomerDetails"];
export type CustomerInList = Schemas["CustomerInList"];
export type Interaction = Schemas["Interaction"];
export type Status = Customer["status"];
export type Address = Customer["addresses"][number];

export const STATUSES: Record<Status, TextKey> = {
  no_contact: "customer.status.no_contact",
  no_interest: "customer.status.no_interest",
  interested: "customer.status.interested",
  regular: "customer.status.regular",
};
export const KINDS: Record<Interaction["kind"], TextKey> = {
  call: "interaction.kind.call",
  visit: "interaction.kind.visit",
  email: "interaction.kind.email",
  message: "interaction.kind.message",
  other: "interaction.kind.other",
};

const TEXTS = [
  "code",
  "name",
  "other_name",
  "tax_id",
  "branch_code",
  "phone",
  "email",
  "website",
  "discount",
  "payment_days",
  "next_contact_on",
  "notes",
] as const;
const ADDRESS = [
  "recipient",
  "line1",
  "line2",
  "district",
  "province",
  "postcode",
  "phone",
] as const;

export interface AddressValues extends Record<(typeof ADDRESS)[number], string> {
  kind: Address["kind"];
  is_default: boolean;
  country: string;
}

/** What the form of a customer holds: empty fields are "". */
export interface Values extends Record<(typeof TEXTS)[number], string> {
  status: Status;
  /** Left out: the one who creates the customer. */
  manager_id?: string | null;
  country: string;
  currency: Currency;
  language: Customer["language"];
  payment_from: Customer["payment_from"];
  addresses: AddressValues[];
  contacts: ContactValues[];
}

export const EMPTY: Values = {
  ...filled(TEXTS, () => ""),
  status: "no_contact",
  country: "TH",
  currency: "THB",
  language: "th",
  payment_from: "invoice_date",
  addresses: [],
  contacts: [],
};
export const NEW_ADDRESS: AddressValues = {
  ...filled(ADDRESS, () => ""),
  kind: "shipping",
  is_default: false,
  country: "TH",
};

export function valuesOf(customer: Customer): Values {
  const { status, manager_id, country, currency, language, payment_from } = customer;
  return {
    ...filled(TEXTS, (name) => customer[name]),
    ...{ status, manager_id, country, currency, language, payment_from },
    addresses: customer.addresses.map((address) => ({
      ...filled(ADDRESS, (name) => address[name]),
      kind: address.kind,
      is_default: address.is_default ?? false,
      country: address.country ?? "TH",
    })),
    contacts: contactValues(customer.contacts),
  };
}

const cleanAddress = (address: AddressValues) => ({
  ...Object.fromEntries(ADDRESS.map((field) => [field, textOrNull(address[field])])),
  kind: address.kind,
  is_default: Boolean(address.is_default),
  country: address.country,
});

/** As the server takes them. */
export function clean(values: Partial<Values>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "contacts") return cleanContacts(value as ContactValues[]);
    if (name === "addresses") return (value as AddressValues[]).map(cleanAddress);
    if (name === "manager_id") return value ?? null;
    if (name === "payment_days") return numberOrNull(value as string);
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const CUSTOMER_FIELDS = {
  code: "vendor.code",
  name: "vendor.name",
  other_name: "vendor.otherName",
  status: "customer.status",
  manager_id: "customer.manager",
  country: "vendor.country",
  tax_id: "vendor.taxId",
  branch_code: "vendor.branch",
  phone: "vendor.phone",
  email: "email",
  website: "vendor.website",
  currency: "vendor.currency",
  language: "customer.language",
  discount: "customer.discount",
  payment_days: "vendor.paymentDays",
  payment_from: "vendor.paymentFrom",
  next_contact_on: "customer.nextContact",
  addresses: "customer.addresses",
  contacts: "vendor.contacts",
  notes: "vendor.notes",
} satisfies Record<keyof Values, TextKey>;
/** Those that the action log names in another way. */
export const CRM_LOG_FIELDS = {
  manager: "customer.manager",
  language: "customer.language",
  discount: "customer.discount",
  next_contact_on: "customer.nextContact",
  addresses: "customer.addresses",
  happened_at: "interaction.when",
  contact_name: "interaction.contact",
  text: "interaction.text",
} satisfies Record<string, TextKey>;

// ---- days and moments of the company, which is in Thailand until it can choose

const OFFSET = "+07:00";
const inThailand = (at: Date) =>
  new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Bangkok",
    dateStyle: "short",
    timeStyle: "short",
  }).format(at);

/** "2026-12-30", so many days or months from today */
export function dayFromToday(days: number, months = 0): string {
  const [year, month, day] = inThailand(new Date()).slice(0, 10).split("-").map(Number);
  // the 31st of a shorter month is its last day
  const last = new Date(Date.UTC(year!, month! + months, 0)).getUTCDate();
  const wanted = Date.UTC(year!, month! - 1 + months, Math.min(day!, months ? last : day!) + days);
  return new Date(wanted).toISOString().slice(0, 10);
}
/** For `<input type="datetime-local">` */
export const localMoment = (at: Date) => inThailand(at).replace(" ", "T");
export const fromLocalMoment = (local: string) => `${local.slice(0, 16)}:00${OFFSET}`;
