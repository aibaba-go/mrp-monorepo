// What the forms of customers and vendors have in common, without their looks.
import type { components } from "@mrp/api-client";

export type Currency = components["schemas"]["VendorDetails"]["currency"];

const ALL_CURRENCIES: Record<Currency, true> = {
  ...{ THB: true, USD: true, EUR: true, CNY: true, JPY: true },
  ...{ SGD: true, MYR: true, HKD: true, GBP: true, AUD: true },
};
export const CURRENCIES = Object.keys(ALL_CURRENCIES) as Currency[];

/** The fields as texts: what is empty is "". */
export const filled = <N extends string>(names: readonly N[], of: (name: N) => unknown) =>
  Object.fromEntries(names.map((name) => [name, String(of(name) ?? "")])) as Record<N, string>;

export const textOrNull = (value?: string) => value?.trim() || null;
export const numberOrNull = (value?: string) => (value?.trim() ? Number(value) : null);

const CONTACT = ["name", "job_title", "phone", "email"] as const;
export type ContactValues = Record<(typeof CONTACT)[number], string>;

export const contactValues = (
  contacts: { [K in (typeof CONTACT)[number]]?: string | null }[],
): ContactValues[] => contacts.map((contact) => filled(CONTACT, (name) => contact[name]));

/** As the server takes them. */
export const cleanContacts = (contacts: Partial<ContactValues>[]) =>
  contacts.map((contact) =>
    Object.fromEntries(CONTACT.map((field) => [field, textOrNull(contact[field])])),
  );
