import type { components } from "@mrp/api-client";

import { filled, textOrNull } from "../../components/partyValues";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
/** `deleted`: like other records; feedback is gone once it is deleted. */
export type Feedback = Schemas["FeedbackDetails"] & { deleted: boolean };
export type FeedbackInList = Schemas["FeedbackInList"];
export type Kind = FeedbackInList["kind"];
export type Solution = NonNullable<FeedbackInList["solution"]>;

export const FEEDBACK_STATUSES: Record<FeedbackInList["status"], TextKey> = {
  open: "feedback.status.open",
  in_progress: "feedback.status.in_progress",
  done: "feedback.status.done",
};
export const FEEDBACK_TONES = {
  open: "warning",
  in_progress: "warning",
  done: "success",
} as const satisfies Record<FeedbackInList["status"], string>;
export const KINDS: Record<Kind, TextKey> = {
  quality: "feedback.kind.quality",
  quantity: "feedback.kind.quantity",
  delivery: "feedback.kind.delivery",
  packaging: "feedback.kind.packaging",
  other: "feedback.kind.other",
};
export const SOLUTIONS: Record<Solution, TextKey> = {
  nothing: "feedback.solution.nothing",
  replacement: "feedback.solution.replacement",
  rework: "feedback.solution.rework",
  bom_change: "feedback.solution.bom_change",
};

const TEXTS = ["code", "text", "reported_on"] as const;

/** What the form of feedback holds: empty fields are "". */
export interface FeedbackValues extends Record<(typeof TEXTS)[number], string> {
  kind: Kind;
  manager_id?: string | null;
  replacement_id?: string | null;
  manufacturing_order_id?: string | null;
  bom_id?: string | null;
}

export const feedbackValues = (one: Feedback): FeedbackValues => ({
  ...filled(TEXTS, (name) => one[name]),
  ...{ kind: one.kind, manager_id: one.manager_id, replacement_id: one.replacement_id },
  ...{ manufacturing_order_id: one.manufacturing_order_id, bom_id: one.bom_id },
});

/** As the server takes them. */
export const cleanFeedback = (values: Partial<FeedbackValues>): Record<string, unknown> =>
  Object.fromEntries(
    Object.entries(values).map(([name, value]) => [name, textOrNull((value as string) ?? "")]),
  );

export const FEEDBACK_FIELDS = {
  code: "vendor.code",
  kind: "feedback.kind",
  text: "feedback.text",
  reported_on: "feedback.reportedOn",
  manager_id: "feedback.manager",
  replacement_id: "feedback.replacement",
  manufacturing_order_id: "production.order",
  bom_id: "log.kind.bom",
} satisfies Record<keyof FeedbackValues, TextKey>;

/** For the action log. */
export const FEEDBACK_LOG_FIELDS: Record<string, TextKey> = {
  ...FEEDBACK_FIELDS,
  status: "status",
  solution: "feedback.solution",
  result: "feedback.result",
  customer: "customer",
  order: "order",
  shipment: "shipment",
  goods: "order.goods",
  manager: "feedback.manager",
  replacement: "feedback.replacement",
  manufacturing_order: "production.order",
  bom: "log.kind.bom",
};
