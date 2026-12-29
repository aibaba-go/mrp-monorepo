import {
  ConfirmDialog,
  FormDialog,
  PageHeader,
  QueryView,
  useDialog,
  useSend,
  useSubmissionKey,
} from "@mrp/ui";
import { Button, Form, Input, Table } from "antd";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Group } from "./fields";
import { useGroups } from "./queries";
import { RowActions } from "./RowActions";

type Dialog = { kind: "new" } | { kind: "edit" | "delete"; group: Group };

/** PG-ITM-05 (FR-ITM-08). */
export function GroupsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const groups = useGroups();
  const send = useSend(key("item-groups"));
  const submissionKey = useSubmissionKey();
  const { dialog, open, close } = useDialog<Dialog>();
  const params = ({ id, version }: Group) => ({
    path: { group_id: id },
    header: { "if-match": `"${version}"` },
  });
  const group = dialog && dialog.kind !== "new" ? dialog.group : undefined;

  const save = async ({ name, code }: { name: string; code?: string }) => {
    if (group) {
      const body = { name, code: code! };
      await send(api.PATCH("/api/v1/item-groups/{group_id}", { params: params(group), body }));
    } else {
      const body = { name, code: code?.trim() || null };
      const header = { "idempotency-key": submissionKey(body) };
      await send(api.POST("/api/v1/item-groups", { params: { header }, body }));
    }
    close();
  };
  return (
    <>
      <PageHeader
        title={t("groups")}
        actions={
          can("items:create") && (
            <Button type="primary" onClick={() => open({ kind: "new" })}>
              {t("group.new")}
            </Button>
          )
        }
      />
      <QueryView query={groups}>
        {(rows) => (
          <Table<Group>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("item.code"), dataIndex: "code" },
              {
                title: t("name"),
                render: (_, { id, name }) => (
                  <Link to={path(`/items?group_id=${id}`)}>{name}</Link>
                ),
              },
              {
                title: t("actions"),
                render: (_, row) => (
                  <RowActions
                    name={row.name}
                    onEdit={() => open({ kind: "edit", group: row })}
                    onDelete={() => open({ kind: "delete", group: row })}
                  />
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && dialog.kind !== "delete" && (
        <FormDialog
          title={t(group ? "group.edit" : "group.new")}
          action={t("group.save")}
          initialValues={group && { name: group.name, code: group.code }}
          submit={save}
          onClose={close}
        >
          <Form.Item
            name="name"
            label={t("name")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={200} />
          </Form.Item>
          <Form.Item
            name="code"
            label={t("item.code")}
            extra={group ? undefined : t("group.code.hint")}
            validateTrigger="onSubmit"
            rules={group && [{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={60} />
          </Form.Item>
        </FormDialog>
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("group.delete.title", { name: dialog.group.name })}
          action={t("delete")}
          danger
          onConfirm={async () => {
            const { group } = dialog;
            await send(api.DELETE("/api/v1/item-groups/{group_id}", { params: params(group) }));
            close();
          }}
          onClose={close}
        >
          {t("group.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
}
