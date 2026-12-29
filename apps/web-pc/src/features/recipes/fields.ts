import type { components } from "@mrp/api-client";

import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
export type Bom = Schemas["BomDetails"];
export type Routing = Schemas["RoutingDetails"];
export type Center = Schemas["WorkCenter"];
export type Item = Schemas["ItemSummary"];
export type RecipeInList = Schemas["RecipeInList"];

export const nameOf = (recipe: { name: string | null; item_name: string }) =>
  recipe.name ?? recipe.item_name;

const text = (value?: string | null) => value?.trim() || null;

/** The fields of every BOM and routing; empty ones are "". */
interface Head {
  /** Chosen for a new one only. */
  item_id?: string;
  code: string;
  name: string;
  notes: string;
}
export const EMPTY_HEAD: Head = { code: "", name: "", notes: "" };
const headOf = ({ code, name, notes }: Bom | Routing): Head => ({
  code,
  name: name ?? "",
  notes: notes ?? "",
});
function cleanHead(values: Partial<Head>): Record<string, unknown> {
  const head: Record<string, unknown> = {};
  for (const field of ["code", "name", "notes"] as const)
    if (field in values) head[field] = text(values[field]);
  return head;
}

// ---- BOMs

export interface LineValues {
  item_id?: string;
  quantity: string;
  /** "" is the unit of the item. */
  sub_unit: string;
  notes: string;
  /** Of an old version: what the quantity was counted in. */
  unit_name?: string;
}
export interface BomValues extends Head {
  routing_ids: string[];
  lines: LineValues[];
}
export const NEW_LINE: LineValues = { quantity: "1", sub_unit: "", notes: "" };

export const linesOf = (lines: Bom["lines"] | Schemas["PastLine"][]): LineValues[] =>
  lines.map(({ item_id, quantity, sub_unit, notes }) => ({
    ...{ item_id, quantity, sub_unit: sub_unit ?? "" },
    notes: notes ?? "",
  }));
export const bomValues = (bom: Bom): BomValues => ({
  ...headOf(bom),
  routing_ids: bom.routings.map(({ id }) => id),
  lines: linesOf(bom.lines),
});
export function cleanBom(values: Partial<BomValues>): Record<string, unknown> {
  const { lines, routing_ids } = values;
  return {
    ...cleanHead(values),
    ...(routing_ids && { routing_ids: [...routing_ids].sort() }),
    ...(lines && {
      lines: lines.map((line) => ({
        item_id: line.item_id,
        quantity: line.quantity?.trim(),
        sub_unit: text(line.sub_unit),
        notes: text(line.notes),
        ...(line.unit_name && { unit_name: line.unit_name }),
      })),
    }),
  };
}

// ---- routings

export interface OperationValues {
  id?: string;
  work_center_id?: string;
  description: string;
  setup_minutes: string;
  cycle_minutes: string;
  capacity: string;
  /** Not there for people who may not see them. */
  fixed_cost?: string;
  variable_cost?: string;
}
export interface RoutingValues extends Head {
  operations: OperationValues[];
}
export const NEW_OPERATION: OperationValues = {
  description: "",
  setup_minutes: "0",
  cycle_minutes: "0",
  capacity: "1",
};

export const operationsOf = (
  operations: Routing["operations"] | Schemas["PastOperation"][],
): OperationValues[] =>
  operations.map((operation) => ({
    ...("id" in operation && { id: operation.id }),
    work_center_id: operation.work_center_id,
    description: operation.description,
    setup_minutes: operation.setup_minutes,
    cycle_minutes: operation.cycle_minutes,
    capacity: operation.capacity,
    ...(operation.fixed_cost != null && { fixed_cost: operation.fixed_cost }),
    ...(operation.variable_cost != null && { variable_cost: operation.variable_cost }),
  }));
export const routingValues = (routing: Routing): RoutingValues => ({
  ...headOf(routing),
  operations: operationsOf(routing.operations),
});
/** `waits` tells which work centers are only time: their operations have nothing else. */
export const cleanRouting =
  (waits: (centerId?: string) => boolean) =>
  (values: Partial<RoutingValues>): Record<string, unknown> => ({
    ...cleanHead(values),
    ...(values.operations && {
      operations: values.operations.map((operation) => {
        const { id, work_center_id, fixed_cost, variable_cost } = operation;
        const number = (value?: string, empty = "0") => value?.trim() || empty;
        return {
          ...(id && { id }),
          work_center_id,
          description: operation.description?.trim(),
          cycle_minutes: number(operation.cycle_minutes),
          ...(!waits(work_center_id) && {
            setup_minutes: number(operation.setup_minutes),
            capacity: number(operation.capacity, "1"),
            ...(fixed_cost !== undefined && { fixed_cost: number(fixed_cost) }),
            ...(variable_cost !== undefined && { variable_cost: number(variable_cost) }),
          }),
        };
      }),
    }),
  });

/** The names of the fields, in the form, in the action log and after a conflict. */
export const RECIPE_FIELDS = {
  product: "recipe.product",
  revision: "recipe.version",
  hourly_rate: "center.rate",
  kind: "center.kind",
  routing_ids: "routings",
  lines: "bom.parts",
  operations: "routing.operations",
} satisfies Record<string, TextKey>;
export const HEAD_FIELDS = {
  code: "item.code",
  name: "name",
  notes: "item.notes",
} satisfies Record<string, TextKey>;
