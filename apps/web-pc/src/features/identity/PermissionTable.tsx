import { Checkbox, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { ACTIONS, hasAction, resources, toggled, type Resource } from "./permissions";

/** Resources and actions as a table of ticks (FR-IAM-19). */
export function PermissionTable(props: {
  given: string[];
  everything: boolean;
  onChange: (permissions: string[]) => void;
}) {
  const { given, everything, onChange } = props;
  const t = useT();
  const { can } = useCompany();
  const isMine = (resource: Resource, action: string) => can(`${resource}:${action}`);
  const someNotMine = resources.some((resource) =>
    ACTIONS.some((action) => hasAction(resource, action) && !isMine(resource, action)),
  );
  return (
    <>
      <Table<{ resource: Resource }>
        rowKey="resource"
        dataSource={resources.map((resource) => ({ resource }))}
        pagination={false}
        columns={[
          { title: t("permissions"), render: (_, row) => t(`resource.${row.resource}`) },
          ...ACTIONS.map((action) => ({
            title: t(`action.${action}`),
            align: "center" as const,
            render: (_: unknown, { resource }: { resource: Resource }) =>
              hasAction(resource, action) && (
                <Checkbox
                  aria-label={`${t(`resource.${resource}`)}: ${t(`action.${action}`)}`}
                  checked={everything || given.includes(`${resource}:${action}`)}
                  // left out, not false: the form decides then
                  {...(!isMine(resource, action) && { disabled: true })}
                  onChange={() => onChange(toggled(given, resource, action))}
                />
              ),
          })),
        ]}
      />
      {someNotMine && !everything && (
        <Typography.Paragraph type="secondary" style={{ margin: "8px 0 0" }}>
          {t("roles.onlyOwn")}
        </Typography.Paragraph>
      )}
    </>
  );
}
