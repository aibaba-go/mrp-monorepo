import { useLayoutEffect, useRef } from "react";
import { useSearchParams } from "react-router";

/** A filter with fixed choices, or nothing: somebody can write anything into an address. */
export const known = <K extends string>(choices: Record<K, unknown>, value?: string) =>
  value !== undefined && Object.hasOwn(choices, value) ? (value as K) : undefined;

/** Page and filters of a list. They live in the address, so that "Back", a reload and a link for a
 * colleague show the same (AC-COM-35). `names` are the query parameters of the endpoint. */
export function useListState<N extends string>(names: readonly N[]) {
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Math.trunc(Number(params.get("page"))) || 1);
  const filters: Partial<Record<N, string>> = {};
  for (const name of names) {
    const value = params.get(name);
    if (value) filters[name] = value;
  }

  // The router gives the parameters of the last render: a press before the next one would bring
  // back what the press before has just cleared.
  const latest = useRef(params);
  useLayoutEffect(() => {
    latest.current = params;
  }, [params]);
  const change = (values: Record<string, string | undefined>) => {
    const after = new URLSearchParams(latest.current);
    for (const [name, value] of Object.entries(values)) {
      if (value) after.set(name, value);
      else after.delete(name);
    }
    latest.current = after;
    setParams(after);
  };

  return {
    page,
    filters,
    filtered: Object.keys(filters).length > 0,
    /** Like the parameter of the endpoint: "name", or "-name" for descending. */
    sort: params.get("sort") ?? undefined,
    sortBy: (sort?: string) => change({ sort, page: undefined }),
    toPage: (next: number) => change({ page: next > 1 ? String(next) : undefined }),
    /** Other filters begin on the first page again. */
    filter: (values: Partial<Record<N, string | undefined>>) =>
      change({ ...values, page: undefined }),
    clear: () => change(Object.fromEntries([...names, "page"].map((name) => [name, undefined]))),
  };
}

export type ListState = Pick<
  ReturnType<typeof useListState>,
  "page" | "filtered" | "toPage" | "clear" | "sort" | "sortBy"
>;
