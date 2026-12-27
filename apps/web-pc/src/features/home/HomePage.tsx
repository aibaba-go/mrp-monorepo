import { createApiClient, getBackendStatus } from "@mrp/api-client";
import { StatusPage } from "@mrp/ui";

import { useT } from "../../i18n";

const client = createApiClient();

export function HomePage() {
  const t = useT();
  return <StatusPage title={t("home.title")} fetchStatus={() => getBackendStatus(client)} />;
}
