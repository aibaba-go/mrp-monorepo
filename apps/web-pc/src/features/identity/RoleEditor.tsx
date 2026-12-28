import { call, type ApiError, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  conflictIn,
  ConflictDialog,
  ErrorAlert,
  PageHeader,
  useDialog,
  useFormSubmit,
  useSubmissionKey,
  useUnsaved,
} from "@mrp/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Form, Input, Space } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { permissionName, samePermissions } from "./permissions";
import { PermissionTable } from "./PermissionTable";
import { roleName } from "./roleName";

type Role = components["schemas"]["RoleDetails"];
type Dialog = { kind: "delete" } | { kind: "conflict"; error: ApiError; theirs: Role };

/** Why this role can only be looked at; the backend refuses the same. */
function useReadOnly(role?: Role) {
  const { can, company } = useCompany();
  if (!role) return undefined;
  if (role.is_administrator) return "roles.readOnly.administrator";
  if (role.id === company.role.id) return "roles.readOnly.own";
  if (!role.permissions.every(can)) return "roles.readOnly.above";
  return undefined;
}

/** PG-IAM-07: one role, or a new one. */
export function RoleEditor({ role }: { role?: Role }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();

  // What the changes are based on. Reading the roles again must not change what is being typed;
  // only an answered conflict replaces it.
  const [base, setBase] = useState(role);
  const baseName = base ? roleName(t, base) : "";
  const reason = useReadOnly(base);
  const editable = !reason && can(base ? "roles:update" : "roles:create");
  const deletable = !!base && !reason && can("roles:delete");

  const [form] = Form.useForm<{ name: string }>();
  const [name, setName] = useState(baseName);
  const [permissions, setPermissions] = useState(base?.permissions ?? []);
  const newName = name !== baseName;
  const newPermissions = !samePermissions(permissions, base?.permissions ?? []);
  const unsaved = useUnsaved(newName || newPermissions);
  const { dialog, open, close } = useDialog<Dialog>();

  const leave = async () => {
    unsaved.saved();
    await queryClient.invalidateQueries({ queryKey: key("roles") });
    void navigate(path("/settings/roles"));
  };
  const show = (theirs: Role, mine: { name?: string; permissions?: string[] } = {}) => {
    const shown = mine.name ?? roleName(t, theirs);
    setBase(theirs);
    setName(shown);
    form.setFieldValue("name", shown);
    setPermissions(mine.permissions ?? theirs.permissions);
  };
  /** Runs a change of an existing role; after a conflict it shows what the others saved. */
  const orConflict = async (change: () => Promise<unknown>) => {
    try {
      await change();
    } catch (error) {
      const conflict = conflictIn(error);
      if (!conflict) throw error;
      const roles = await call(api.GET("/api/v1/roles"));
      const theirs = roles.find(({ id }) => id === base!.id);
      if (!theirs) throw error; // deleted a moment later
      open({ kind: "conflict", error: conflict, theirs });
    }
  };
  // Only what was changed: a preset role that keeps its name stays translated, and what others
  // changed elsewhere in the role stays.
  const mine = { ...(newName && { name }), ...(newPermissions && { permissions }) };
  const params = (version: number) => ({
    path: { role_id: base!.id },
    header: { "if-match": `"${version}"` },
  });
  const save = async (version: number) => {
    const body = mine;
    await call(api.PATCH("/api/v1/roles/{role_id}", { params: params(version), body }));
    await leave();
  };

  const { run, pending, error } = useFormSubmit(
    form,
    async (values) => {
      if (base) return orConflict(() => save(base.version));
      const body = { name: values.name, permissions };
      const header = { "idempotency-key": submissionKey(body) };
      await call(api.POST("/api/v1/roles", { params: { header }, body }));
      await leave();
    },
    { "error.name_taken": "name" },
  );
  const remove = () =>
    orConflict(async () => {
      await call(api.DELETE("/api/v1/roles/{role_id}", { params: params(base!.version) }));
      await leave();
    });

  const words = (list: string[]) =>
    list.map((permission) => permissionName(t, permission)).join(", ") || t("roles.nothing");
  const differences = (theirs: Role) =>
    [
      {
        field: t("name"),
        changed: newName || roleName(t, theirs) !== baseName,
        theirs: roleName(t, theirs),
        mine: newName ? name : undefined,
      },
      {
        field: t("permissions"),
        changed: newPermissions || !samePermissions(theirs.permissions, base!.permissions),
        theirs: words(theirs.permissions),
        mine: newPermissions ? words(permissions) : undefined,
      },
    ].filter(({ changed }) => changed);

  return (
    <>
      {unsaved.dialog}
      <PageHeader
        title={base ? baseName : t("roles.new")}
        actions={
          deletable && (
            <Button danger onClick={() => open({ kind: "delete" })}>
              {t("roles.delete")}
            </Button>
          )
        }
      />
      {reason && <Alert type="info" showIcon message={t(reason)} style={{ marginBottom: 16 }} />}
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        disabled={!editable}
        initialValues={{ name: baseName }}
        onValuesChange={(_, values) => setName(values.name)}
        onFinish={(values) => void run(values)}
        style={{ maxWidth: 720 }}
      >
        <ErrorAlert error={error} />
        <Form.Item
          name="name"
          label={t("name")}
          validateTrigger="onSubmit"
          rules={[{ required: true, whitespace: true, message: t("required") }]}
        >
          <Input autoFocus={!base} autoComplete="off" maxLength={100} />
        </Form.Item>
        <PermissionTable
          given={permissions}
          everything={!!base?.is_administrator}
          onChange={setPermissions}
        />
        <Space style={{ marginTop: 16 }}>
          {editable && (
            <Button type="primary" htmlType="submit" loading={pending}>
              {t("roles.save")}
            </Button>
          )}
          <Button disabled={false} onClick={() => void navigate(path("/settings/roles"))}>
            {t(editable ? "cancel" : "back")}
          </Button>
        </Space>
      </Form>
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("roles.delete.title", { name: baseName })}
          action={t("roles.delete")}
          danger
          onConfirm={remove}
          onClose={close}
        >
          {t("roles.delete.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "conflict" && (
        <ConflictDialog
          conflict={dialog.error}
          differences={differences(dialog.theirs)}
          onLoad={() => {
            show(dialog.theirs);
            close();
          }}
          onKeep={() =>
            orConflict(async () => {
              show(dialog.theirs, mine);
              await save(dialog.theirs.version);
              close();
            })
          }
          onClose={close}
        />
      )}
    </>
  );
}
