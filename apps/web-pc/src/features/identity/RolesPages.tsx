import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  ErrorAlert,
  Loading,
  PageHeader,
  QueryView,
  useDialog,
  useFormSubmit,
  useUnsaved,
} from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Form, Input, Space, Table, Typography } from "antd";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { NotFoundPage } from "../../layout/OfficeLayout";
import { ACTIONS, hasAction, resources, toggled, type Resource } from "./permissions";
import { roleName } from "./roleName";

type Role = components["schemas"]["RoleDetails"];

function useRoles() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("roles", "all"),
    queryFn: () => call(api.GET("/api/v1/roles")),
  });
}

/** PG-IAM-06: all roles of the company (FR-IAM-19). */
export function RolesPage() {
  const t = useT();
  const { can, path } = useCompany();
  const navigate = useNavigate();
  const roles = useRoles();
  const summary = (role: Role) => {
    if (role.is_administrator) return t("roles.everything");
    const parts = resources
      .map((resource) => {
        const given = ACTIONS.filter((a) => role.permissions.includes(`${resource}:${a}`));
        return given.length
          ? `${t(`resource.${resource}`)}: ${given.map((a) => t(`action.${a}`)).join(", ")}`
          : "";
      })
      .filter(Boolean);
    return parts.join("; ") || t("roles.nothing");
  };
  return (
    <>
      <PageHeader
        title={t("roles")}
        actions={
          can("roles:create") && (
            <Button type="primary" onClick={() => void navigate(path("/settings/roles/new"))}>
              {t("roles.new")}
            </Button>
          )
        }
      />
      <QueryView query={roles}>
        {(rows) => (
          <Table<Role>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              {
                title: t("role"),
                render: (_, role) => (
                  <Link to={path(`/settings/roles/${role.id}`)}>{roleName(t, role)}</Link>
                ),
              },
              { title: t("permissions"), render: (_, role) => summary(role) },
            ]}
          />
        )}
      </QueryView>
    </>
  );
}

export function NewRolePage() {
  return <RoleEditor />;
}

export function RolePage() {
  const { roleId } = useParams();
  const query = useRoles();
  // Never edit what an earlier page has read: saving would undo what others changed since.
  if (!query.isFetchedAfterMount) return <Loading />;
  return (
    <QueryView query={query}>
      {(roles) => {
        const role = roles.find(({ id }) => id === roleId);
        return role ? <RoleEditor key={role.id} role={role} /> : <NotFoundPage />;
      }}
    </QueryView>
  );
}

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
function RoleEditor({ role }: { role?: Role }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const reason = useReadOnly(role);
  const editable = !reason && can(role ? "roles:update" : "roles:create");
  const deletable = !!role && !reason && can("roles:delete");

  // What the page started with: reading the roles again must not change what is being typed.
  const [before] = useState({
    name: role ? roleName(t, role) : "",
    permissions: role?.permissions ?? [],
  });
  const [form] = Form.useForm<{ name: string }>();
  const [name, setName] = useState(before.name);
  const [permissions, setPermissions] = useState(before.permissions);
  const newName = name !== before.name;
  const newPermissions =
    [...permissions].sort().join() !== [...before.permissions].sort().join();
  const unsaved = useUnsaved(newName || newPermissions);
  const { dialog, open, close } = useDialog<"delete">();

  const leave = async () => {
    unsaved.saved();
    await queryClient.invalidateQueries({ queryKey: key("roles") });
    void navigate(path("/settings/roles"));
  };
  const { run, pending, error } = useFormSubmit(
    form,
    async (values) => {
      if (!role)
        await call(api.POST("/api/v1/roles", { body: { name: values.name, permissions } }));
      else {
        // Only what was changed: a preset role that keeps its name stays translated.
        const body = {
          ...(newName && { name: values.name }),
          ...(newPermissions && { permissions }),
        };
        const params = { path: { role_id: role.id } };
        await call(api.PATCH("/api/v1/roles/{role_id}", { params, body }));
      }
      await leave();
    },
    { "error.name_taken": "name" },
  );
  const remove = async () => {
    await call(api.DELETE("/api/v1/roles/{role_id}", { params: { path: { role_id: role!.id } } }));
    await leave();
  };

  return (
    <>
      {unsaved.dialog}
      <PageHeader
        title={role ? before.name : t("roles.new")}
        actions={
          deletable && (
            <Button danger onClick={() => open("delete")}>
              {t("roles.delete")}
            </Button>
          )
        }
      />
      {reason && (
        <Alert type="info" showIcon message={t(reason)} style={{ marginBottom: 16 }} />
      )}
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        disabled={!editable}
        initialValues={{ name: before.name }}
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
          <Input autoFocus={!role} autoComplete="off" maxLength={100} />
        </Form.Item>
        <PermissionTable
          given={permissions}
          everything={!!role?.is_administrator}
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
      {dialog && (
        <ConfirmDialog
          title={t("roles.delete.title", { name: before.name })}
          action={t("roles.delete")}
          danger
          onConfirm={remove}
          onClose={close}
        >
          {t("roles.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

function PermissionTable(props: {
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
