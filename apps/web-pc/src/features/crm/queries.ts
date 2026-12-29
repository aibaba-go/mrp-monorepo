import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

/** The members who look after customers; only the active ones can get more. */
export function useManagers() {
  const { api, can, key } = useCompany();
  return useQuery({
    queryKey: key("customer-managers"),
    queryFn: () => call(api.GET("/api/v1/customer-managers")),
    enabled: can("customers:read"),
  });
}

export const readCustomer = (api: ReturnType<typeof useCompany>["api"], id: string) =>
  call(api.GET("/api/v1/customers/{customer_id}", { params: { path: { customer_id: id } } }));
