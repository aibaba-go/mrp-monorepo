import type { components } from "@mrp/api-client";

import { filled, textOrNull } from "../../components/partyValues";
import { splitQuantities } from "../../components/quantities";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Inquiry = Schemas["InquiryDetails"];
export type InquiryInList = Schemas["InquirySummary"];
export type InquiryLine = Inquiry["lines"][number];
type Status = Inquiry["status"];

export const INQUIRY_STATUSES: Record<Status, TextKey> = {
  new: "inquiry.status.new",
  evaluating: "inquiry.status.evaluating",
  quoted: "inquiry.status.quoted",
  won: "inquiry.status.won",
  lost: "inquiry.status.lost",
};

const TEXTS = [
  "code",
  "title",
  "lost_reason",
  "contact_name",
  "customer_reference",
  "received_on",
  "wanted_on",
  "notes",
] as const;

export interface LineValues {
  /** Of a line that is there already. */
  id?: string;
  requirement: string;
  item_id?: string | null;
  unit_id?: string;
  /** "100, 200, 500" */
  quantities: string;
}

/** What the form of an inquiry holds: empty fields are "". */
export interface InquiryValues extends Record<(typeof TEXTS)[number], string> {
  /** Chosen for a new one only. */
  customer_id?: string;
  status: Status;
  /** Left out: the one who creates the inquiry. */
  manager_id?: string | null;
  lines: LineValues[];
}

export const emptyInquiry = (today: string, unit_id?: string): InquiryValues => ({
  ...filled(TEXTS, () => ""),
  received_on: today,
  status: "new",
  lines: [{ requirement: "", unit_id, quantities: "" }],
});

export function inquiryValues(inquiry: Inquiry): InquiryValues {
  const { status, manager_id, lines } = inquiry;
  return {
    ...filled(TEXTS, (name) => inquiry[name]),
    ...{ status, manager_id },
    lines: lines.map(({ id, requirement, item_id, unit_id, quantities }) => ({
      ...{ id, requirement, item_id, unit_id },
      quantities: quantities.join(", "),
    })),
  };
}

const cleanLine = ({ id, requirement, item_id, unit_id, quantities }: LineValues) => ({
  id: id ?? null,
  requirement: requirement.trim(),
  item_id: item_id ?? null,
  unit_id: unit_id ?? null,
  // as the server keeps them, so that another order alone is no change
  quantities: splitQuantities(quantities).sort((a, b) => Number(a) - Number(b)),
});

/** As the server takes them. */
export function cleanInquiry(values: Partial<InquiryValues>): Record<string, unknown> {
  const one = (name: string, value: unknown) => {
    if (name === "lines") return (value as LineValues[]).map(cleanLine);
    if (name === "manager_id") return value ?? null;
    return textOrNull(value as string);
  };
  return Object.fromEntries(Object.entries(values).map(([name, v]) => [name, one(name, v)]));
}

/** The names of the fields, in the form, in the action log and after a conflict. */
export const INQUIRY_FIELDS = {
  code: "vendor.code",
  title: "inquiry.title",
  customer_id: "customer",
  status: "customer.status",
  lost_reason: "inquiry.lostReason",
  contact_name: "inquiry.contact",
  customer_reference: "inquiry.reference",
  received_on: "inquiry.received",
  wanted_on: "inquiry.wanted",
  manager_id: "customer.manager",
  notes: "vendor.notes",
  lines: "inquiry.lines",
} satisfies Record<keyof InquiryValues, TextKey>;
/** Those that the action log names in another way for other kinds of records, or not at all. */
export const INQUIRY_LOG_FIELDS = {
  title: "inquiry.title",
  customer: "customer",
  lost_reason: "inquiry.lostReason",
  contact_name: "inquiry.contact",
  lines: "inquiry.lines",
  customer_reference: "inquiry.reference",
  received_on: "inquiry.received",
  wanted_on: "inquiry.wanted",
} satisfies Record<string, TextKey>;
