import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";

import { useCompany } from "../../layout/company";

export function useGroups() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("item-groups"),
    queryFn: () => call(api.GET("/api/v1/item-groups")),
  });
}

export function useUnits() {
  const { api, key } = useCompany();
  return useQuery({ queryKey: key("units"), queryFn: () => call(api.GET("/api/v1/units")) });
}
