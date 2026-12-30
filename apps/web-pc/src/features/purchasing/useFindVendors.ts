import { call } from "@mrp/api-client";

import { useCompany } from "../../layout/company";

/** For `RecordField`: the first vendors by name. */
export function useFindVendors() {
  const { api } = useCompany();
  return async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/vendors", { params: { query } }))).items;
  };
}
