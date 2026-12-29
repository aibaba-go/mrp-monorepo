import { Button, Space } from "antd";

import { useT } from "../i18n";

/** "Edit" and "Delete" in a row of the short lists; what is false is not shown. */
export function RowActions(props: {
  name: string;
  onEdit: false | (() => void);
  onDelete: false | (() => void);
}) {
  const t = useT();
  const button = (action: "edit" | "delete", onClick: () => void) => (
    <Button size="small" aria-label={`${t(action)}: ${props.name}`} onClick={onClick}>
      {t(action)}
    </Button>
  );
  return (
    <Space size={4} wrap>
      {props.onEdit && button("edit", props.onEdit)}
      {props.onDelete && button("delete", props.onDelete)}
    </Space>
  );
}
