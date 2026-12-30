import type { MenuEntry } from "@mrp/ui";

import { IMPORTS } from "../components/ImportButton";
import { useT } from "../i18n";
import { useCompany } from "./company";

/** The pages that this person may open in this company, in menu order (FR-COM-18). */
export function useMenu(): MenuEntry[] {
  const t = useT();
  const { can, path } = useCompany();
  const master = t("masterData");
  const production = t("production");
  const group = t("settings");
  const pages: (MenuEntry & { needs?: string })[] = [
    { path: path(""), label: t("home"), icon: "home" },
    ...(
      [
        ["/customers/today", "today", "today", "customers"],
        ["/customers", "customers", "customer", "customers"],
        ["/customers/contacts", "contacts", "contact", "customers"],
        ["/inquiries", "inquiries", "inquiry", "inquiries"],
        ["/quotations", "quotations", "quotation", "quotations"],
        ["/customer-orders", "orders", "order", "customer_orders"],
        ["/feedback", "feedback", "feedback", "feedback"],
      ] as const
    ).map(([address, label, icon, resource]) => ({
      path: path(address),
      label: t(label),
      icon,
      group: t("sales"),
      needs: `${resource}:read`,
    })),
    { path: path("/items"), label: t("items"), icon: "item", group: master, needs: "items:read" },
    {
      path: path("/items/groups"),
      label: t("groups"),
      icon: "group",
      group: master,
      needs: "items:read",
    },
    {
      path: path("/items/units"),
      label: t("units"),
      icon: "unit",
      group: master,
      needs: "items:read",
    },
    { path: path("/boms"), label: t("boms"), icon: "bom", group: production, needs: "boms:read" },
    {
      path: path("/routings"),
      label: t("routings"),
      icon: "routing",
      group: production,
      needs: "routings:read",
    },
    {
      path: path("/work-centers"),
      label: t("centers"),
      icon: "center",
      group: production,
      needs: "work_centers:read",
    },
    {
      path: path("/shipments"),
      label: t("shipments"),
      icon: "shipment",
      group: t("inventory"),
      needs: "shipments:read",
    },
    {
      path: path("/manufacturing-orders"),
      label: t("productions"),
      icon: "production",
      group: t("production"),
      needs: "manufacturing_orders:read",
    },
    ...(
      [
        ["/stock", "stock", "stock", "stock"],
        ["/lots", "lots", "lot", "stock"],
        ["/write-offs", "offs", "writeOff", "stock"],
        ["/stock-movement", "movement", "movement", "costs"],
        ["/locations", "locations", "place", "stock"],
      ] as const
    )
      .filter(() => can("stock:read"))
      .map(([address, label, icon, resource]) => ({
        path: path(address),
        label: t(label),
        icon,
        group: t("inventory"),
        needs: `${resource}:read`,
      })),
    {
      path: path("/requirements"),
      label: t("requirements"),
      icon: "need",
      group: t("purchasing"),
      needs: "purchase_orders:read",
    },
    {
      path: path("/purchase-orders"),
      label: t("purchases"),
      icon: "purchase",
      group: t("purchasing"),
      needs: "purchase_orders:read",
    },
    {
      path: path("/vendors"),
      label: t("vendors"),
      icon: "vendor",
      group: t("purchasing"),
      needs: "vendors:read",
    },
    {
      path: path("/exchange-rates"),
      label: t("rates"),
      icon: "rate",
      group: t("purchasing"),
      needs: "costs:read",
    },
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
      path: path("/settings/company"),
      label: t("companySettings"),
      icon: "company",
      group,
      needs: "settings:read",
    },
    {
      path: path("/settings/numbers"),
      label: t("numbers"),
      icon: "number",
      group,
      needs: "settings:read",
    },
    {
      path: path("/settings/log"),
      label: t("log"),
      icon: "log",
      group,
      needs: "members:read",
    },
  ];
  return pages
    .filter(({ needs }) => !needs || can(needs))
    .map((page) => ({
      ...page,
      also: Object.entries(IMPORTS)
        .filter(([, { list }]) => path(list) === page.path)
        .map(([kind]) => path(`/import/${kind}`)),
    }));
}
