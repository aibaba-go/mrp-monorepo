import type { components } from "@mrp/api-client";

import type { TextKey } from "../../i18n";

export type Item = components["schemas"]["ItemDetails"];
export type Group = components["schemas"]["Group"];
export type Unit = components["schemas"]["UnitDetails"];

/** Until a company can choose its own. */
export const CURRENCY = "THB";

/** What the form of an item holds: empty fields are "". */
export interface Values {
  code: string;
  name: string;
  group_id?: string;
  unit_id?: string;
  source: Item["source"];
  is_sellable: boolean;
  is_stocked: boolean;
  separate_order: boolean;
  selling_price: string;
  reorder_point: string;
  min_production_quantity: string;
  barcode: string;
  notes: string;
  /** For a new item only; later there is a button. */
  draft?: boolean;
}

export const EMPTY: Values = {
  code: "",
  name: "",
  source: "made",
  is_sellable: true,
  is_stocked: true,
  separate_order: false,
  selling_price: "",
  reorder_point: "",
  min_production_quantity: "",
  barcode: "",
  notes: "",
};

export function valuesOf(item: Item): Values {
  const { code, name, group_id, unit_id, source, is_sellable, is_stocked, separate_order } = item;
  return {
    ...{ code, name, group_id, unit_id, source, is_sellable, is_stocked, separate_order },
    selling_price: item.selling_price ?? "",
    reorder_point: item.reorder_point ?? "",
    min_production_quantity: item.min_production_quantity ?? "",
    barcode: item.barcode ?? "",
    notes: item.notes ?? "",
  };
}

const trimmed = (value: unknown) => (typeof value === "string" ? value.trim() || null : value);

/** As the server takes them. The page does not send what the form does not show, and the server
 * empties it. */
export const clean = (values: Partial<Values>): Record<string, unknown> =>
  Object.fromEntries(
    Object.entries(values)
      .filter(([field]) => field !== "draft")
      .map(([field, value]) => [field, trimmed(value)]),
  );

/** The filled fields; for the others the server has its defaults. */
export function newItem({ draft, ...values }: Values): components["schemas"]["NewItem"] {
  const filled = Object.entries(clean(values)).filter(([, value]) => value != null);
  const state = draft ? "draft" : "active";
  return { ...Object.fromEntries(filled), state } as components["schemas"]["NewItem"];
}

/** The names of the fields, in the form, in the list, in the action log and after a conflict. */
export const ITEM_FIELDS = {
  code: "item.code",
  name: "item.name",
  group: "item.group",
  unit: "item.unit",
  source: "item.source",
  state: "item.state",
  is_sellable: "item.isSellable",
  is_stocked: "item.isStocked",
  separate_order: "item.separateOrder",
  selling_price: "item.price",
  reorder_point: "item.reorderPoint",
  min_production_quantity: "item.minProduction",
  barcode: "item.barcode",
  notes: "item.notes",
} satisfies Record<string, TextKey>;
