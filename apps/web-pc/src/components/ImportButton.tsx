import { Button } from "antd";
import { useNavigate } from "react-router";

import { useT, type TextKey } from "../i18n";
import { useCompany } from "../layout/company";

/** What can be imported, and whose rights it needs (FR-COM-27). */
export const IMPORTS = {
  items: { resource: "items", title: "import.items", list: "/items" },
  vendors: { resource: "vendors", title: "import.vendors", list: "/vendors" },
  "purchase-terms": { resource: "vendors", title: "import.terms", list: "/vendors" },
  customers: { resource: "customers", title: "import.customers", list: "/customers" },
  stock: { resource: "stock", title: "import.stock", list: "/lots" },
  boms: { resource: "boms", title: "import.boms", list: "/boms" },
} satisfies Record<string, { resource: string; title: TextKey; list: string }>;
export type ImportName = keyof typeof IMPORTS;

/** Beside "New" of a list; nothing for people who may not. */
export function ImportButton(props: { kind: ImportName; text?: TextKey }) {
  const { kind, text = "import" } = props;
  const t = useT();
  const { can, path } = useCompany();
  const navigate = useNavigate();
  const { resource } = IMPORTS[kind];
  if (!can(`${resource}:create`) || !can(`${resource}:update`)) return null;
  return <Button onClick={() => void navigate(path(`/import/${kind}`))}>{t(text)}</Button>;
}
