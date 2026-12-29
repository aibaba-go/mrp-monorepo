import { Button, Space } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";

/** "Edit" and "Delete" in a row of the short lists. */
export function RowActions(props: { name: string; onEdit: () => void; onDelete: () => void }) {
  const t = useT();
  const { can } = useCompany();
  const button = (action: "edit" | "delete", onClick: () => void) => (
    <Button size="small" aria-label={`${t(action)}: ${props.name}`} onClick={onClick}>
      {t(action)}
    </Button>
  );
  return (
    <Space size={4} wrap>
      {can("items:update") && button("edit", props.onEdit)}
      {can("items:delete") && button("delete", props.onDelete)}
    </Space>
  );
}
