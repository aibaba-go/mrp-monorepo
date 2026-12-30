import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

/** Those who can be responsible for an order. */
export function useProductionManagers() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("manufacturing-orders", "managers"),
    queryFn: () => call(api.GET("/api/v1/manufacturing-orders/managers")),
  });
}

function useFind(source?: "made") {
  const { api } = useCompany();
  return async (q?: string) => {
    const query = { q, source, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
}

export const useFindProducts = () => useFind("made");
export const useFindParts = () => useFind();
