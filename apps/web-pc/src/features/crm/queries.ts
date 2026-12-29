import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

/** The members who can look after a customer. */
export function useManagers() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("customer-managers"),
    queryFn: () => call(api.GET("/api/v1/customer-managers")),
  });
}
