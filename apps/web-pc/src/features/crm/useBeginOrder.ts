import { call, type components } from "@mrp/api-client";
import { useSubmissionKey } from "@mrp/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { useCompany } from "../../layout/company";

/** Makes an order and opens it, after its dialog is closed: until then the dialog would ask about
 * what was typed. */
export function useBeginOrder(close?: () => void) {
  const { api, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const [made, setMade] = useState<string>();
  useEffect(() => {
    if (made) void navigate(path(`/customer-orders/${made}`));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  return async (body: components["schemas"]["NewCustomerOrder"]) => {
    const params = { header: { "idempotency-key": submissionKey(body) } };
    const { id } = await call(api.POST("/api/v1/customer-orders", { params, body }));
    void queryClient.invalidateQueries({ queryKey: key("customer-orders", "list") });
    close?.();
    setMade(id);
  };
}
