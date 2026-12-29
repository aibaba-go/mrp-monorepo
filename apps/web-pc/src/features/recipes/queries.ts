import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

export function useCenters() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("work-centers"),
    queryFn: () => call(api.GET("/api/v1/work-centers")),
  });
}

/** For `RecordField`: the first items by name. */
export function useFindItems(source?: "made" | "purchased") {
  const { api } = useCompany();
  return async (q?: string) => {
    const query = { q, sort: "name", page_size: 50, source };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
}

/** The numbers and names of an item that an address has named. */
export function useItem(id?: string) {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("items", "one", id ?? ""),
    queryFn: () =>
      call(api.GET("/api/v1/items/{item_id}", { params: { path: { item_id: id! } } })),
    enabled: Boolean(id),
  });
}
