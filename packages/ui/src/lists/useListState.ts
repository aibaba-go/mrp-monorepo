import { useSearchParams } from "react-router";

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

  const change = (values: Record<string, string | undefined>) =>
    setParams((before) => {
      const after = new URLSearchParams(before);
      for (const [name, value] of Object.entries(values)) {
        if (value) after.set(name, value);
        else after.delete(name);
      }
      return after;
    });

  return {
    page,
    filters,
    filtered: Object.keys(filters).length > 0,
    toPage: (next: number) => change({ page: next > 1 ? String(next) : undefined }),
    /** Other filters begin on the first page again. */
    filter: (values: Partial<Record<N, string | undefined>>) =>
      change({ ...values, page: undefined }),
    clear: () => setParams({}),
  };
}

export type ListState = Pick<
  ReturnType<typeof useListState>,
  "page" | "filtered" | "toPage" | "clear"
>;
