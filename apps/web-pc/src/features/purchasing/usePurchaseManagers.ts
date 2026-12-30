import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

/** The members who look after purchase orders; only the active ones can get more. */
export function usePurchaseManagers() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("purchase-managers"),
    queryFn: () => call(api.GET("/api/v1/purchase-orders/managers")),
  });
}
