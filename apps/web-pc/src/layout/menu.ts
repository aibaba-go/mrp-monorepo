import type { MenuEntry } from "@mrp/ui";

import { useT } from "../i18n";
import { useCompany } from "./company";

/** The pages that this person may open in this company, in menu order (FR-COM-18). */
export function useMenu(): MenuEntry[] {
  const t = useT();
  const { can, path } = useCompany();
  const group = t("settings");
  const pages: (MenuEntry & { needs?: string })[] = [
    { path: path(""), label: t("home"), icon: "home" },
    {
      path: path("/settings/members"),
      label: t("members"),
      icon: "members",
      group,
      needs: "members:read",
    },
    {
      path: path("/settings/roles"),
      label: t("roles"),
      icon: "roles",
      group,
      needs: "roles:read",
    },
    {
      path: path("/settings/log"),
      label: t("log"),
      icon: "log",
      group,
      needs: "members:read",
    },
  ];
  return pages.filter(({ needs }) => !needs || can(needs));
}
