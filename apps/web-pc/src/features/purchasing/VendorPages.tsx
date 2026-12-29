import { call } from "@mrp/api-client";
import { Loading, QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";

import { useCompany } from "../../layout/company";
import { VendorEditor } from "./VendorEditor";

/** PG-PUR-06, new */
export const NewVendorPage = () => <VendorEditor />;

/** PG-PUR-06 */
export function VendorPage() {
  const { vendorId = "" } = useParams();
  return <OneVendor key={vendorId} id={vendorId} />;
}

function OneVendor({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("vendors", "one", id),
    queryFn: () =>
      call(api.GET("/api/v1/vendors/{vendor_id}", { params: { path: { vendor_id: id } } })),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(vendor) => <VendorEditor vendor={vendor} />}</QueryView>;
}
