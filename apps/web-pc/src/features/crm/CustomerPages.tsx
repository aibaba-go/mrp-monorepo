import { call } from "@mrp/api-client";
import { Loading, QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";

import { useCompany } from "../../layout/company";
import { CustomerEditor } from "./CustomerEditor";

/** PG-CRM-02, new */
export const NewCustomerPage = () => <CustomerEditor />;

/** PG-CRM-02 */
export function CustomerPage() {
  const { customerId = "" } = useParams();
  return <OneCustomer key={customerId} id={customerId} />;
}

function OneCustomer({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("customers", "one", id),
    queryFn: () =>
      call(
        api.GET("/api/v1/customers/{customer_id}", {
          params: { path: { customer_id: id } },
        }),
      ),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return (
    <QueryView query={query}>{(customer) => <CustomerEditor customer={customer} />}</QueryView>
  );
}
