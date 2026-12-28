import { ApiError, call } from "@mrp/api-client";
import { announceSessionChange, EntryPage, ErrorPanel, Loading, page } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";

import { useT } from "../../i18n";
import { api } from "../../services";
import { useLinkSecret } from "../identity/linkSecret";

/** PG-ADM-04: the page that "Enter" in the platform administration opens (FR-ADM-08). */
export function VisitPage() {
  const t = useT();
  const token = useLinkSecret();
  return (
    <EntryPage title={t("visit.title")}>
      {token ? <Entering key={token} token={token} /> : <p role="alert">{t("visit.noLink")}</p>}
    </EntryPage>
  );
}

function Entering({ token }: { token: string }) {
  // a query, because React runs an effect twice during development and the link works once
  const { error, refetch, isFetching } = useQuery({
    queryKey: ["visit", token],
    staleTime: Infinity,
    queryFn: async () => {
      const { company_id } = await call(api.POST("/api/v1/auth/visit", { body: { token } }));
      announceSessionChange(); // whoever was signed in here before is not any more
      page.replace(`/c/${company_id}`);
      return company_id;
    },
  });
  if (!error) return <Loading />;
  const final = error instanceof ApiError && error.code === "visit_link_invalid";
  return (
    <ErrorPanel error={error} retry={final ? undefined : () => void refetch()} busy={isFetching} />
  );
}
