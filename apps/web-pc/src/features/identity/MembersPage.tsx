import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  FormDialog,
  LinkDialog,
  PageHeader,
  QueryView,
  StatusTag,
  useDialog,
  useMe,
} from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Form, Input, Select, Space, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { useCompany, type Me } from "../../layout/company";
import { roleName } from "./roleName";

type Schemas = components["schemas"];
type Member = Schemas["Member"];
type Invitation = Schemas["InvitationSummary"];
type Role = Schemas["RoleSummary"];
type Row = ({ member: Member } | { invitation: Invitation }) & {
  id: string;
  name: string;
  email: string;
  role: Role;
  status: "active" | "inactive" | "invited" | "expired";
};

type RowDialog =
  | { kind: "renew" | "withdraw"; invitation: Invitation }
  | { kind: "role" | "deactivate" | "activate" | "remove"; member: Member };
type Dialog =
  | RowDialog
  | { kind: "invite" }
  | { kind: "link"; email: string; made: Schemas["InvitationLink"] };

const TONE = { active: "success", inactive: "neutral", invited: "neutral", expired: "warning" } as const;

function rowsOf({ members, invitations }: { members: Member[]; invitations: Invitation[] }): Row[] {
  return [
    ...members.map((member) => ({ ...member, member })),
    ...invitations.map((invitation) => ({
      invitation,
      id: invitation.id,
      name: "",
      email: invitation.email,
      role: invitation.role,
      status: invitation.expired ? ("expired" as const) : ("invited" as const),
    })),
  ];
}

/** The roles this member may give to others (FR-IAM-20). */
function useAssignableRoles(enabled: boolean) {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("roles", "assignable"),
    queryFn: () => call(api.GET("/api/v1/roles/assignable")),
    enabled,
  });
}

/** PG-IAM-05: members and open invitations (FR-IAM-18). */
export function MembersPage() {
  const t = useT();
  const { api, can, company, key } = useCompany();
  const me = useMe<Me>();
  const { dialog, open, close } = useDialog<Dialog>();
  const people = useQuery({
    queryKey: key("members"),
    queryFn: async () => {
      const [members, invitations] = await Promise.all([
        call(api.GET("/api/v1/members")),
        call(api.GET("/api/v1/invitations")),
      ]);
      return { members, invitations };
    },
  });
  const assignable = useAssignableRoles(can("members:create") || can("members:update"));

  // Nobody acts on somebody with more rights: what the backend would refuse is not offered.
  const mayActOn = (role: Role) =>
    company.role.is_administrator ||
    (!role.is_administrator && (assignable.data?.some(({ id }) => id === role.id) ?? true));

  const actionsOf = (row: Row): RowDialog[] => {
    if (!mayActOn(row.role)) return [];
    if ("invitation" in row) {
      const { invitation } = row;
      if (!can("members:create")) return [];
      return [{ kind: "renew", invitation }, { kind: "withdraw", invitation }];
    }
    const { member } = row;
    const actions: RowDialog[] = [];
    if (can("members:update")) {
      if (row.email !== me.email) actions.push({ kind: "role", member });
      actions.push({ kind: row.status === "active" ? "deactivate" : "activate", member });
    }
    if (can("members:delete")) actions.push({ kind: "remove", member });
    return actions;
  };

  return (
    <>
      <PageHeader
        title={t("members")}
        actions={
          can("members:create") && (
            <Button type="primary" onClick={() => open({ kind: "invite" })}>
              {t("invite")}
            </Button>
          )
        }
      />
      <QueryView query={people}>
        {(data) => (
          <Table<Row>
            rowKey="id"
            dataSource={rowsOf(data)}
            pagination={false}
            columns={[
              { title: t("name"), render: (_, row) => row.name || "–" },
              { title: t("email"), dataIndex: "email" },
              { title: t("role"), render: (_, row) => roleName(t, row.role) },
              {
                title: t("status"),
                render: (_, { status }) => (
                  <StatusTag tone={TONE[status]}>{t(`status.${status}`)}</StatusTag>
                ),
              },
              {
                title: t("actions"),
                render: (_, row) => (
                  <Space size={4} wrap>
                    {actionsOf(row).map((action) => (
                      <Button
                        key={action.kind}
                        size="small"
                        aria-label={`${t(`members.${action.kind}`)}: ${row.name || row.email}`}
                        onClick={() => open(action)}
                      >
                        {t(`members.${action.kind}`)}
                      </Button>
                    ))}
                  </Space>
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && <MemberDialog dialog={dialog} open={open} close={close} />}
    </>
  );
}

function MemberDialog(props: {
  dialog: Dialog;
  open: (dialog: Dialog) => void;
  close: () => void;
}) {
  const { dialog, open, close } = props;
  const t = useT();
  const { api, key } = useCompany();
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: key("members") });
  /** The list is read again also after a refusal: somebody else may have changed it. */
  const send = async <T,>(request: Parameters<typeof call<T>>[0]): Promise<T> => {
    try {
      return await call(request);
    } finally {
      await refresh();
    }
  };

  switch (dialog.kind) {
    case "invite":
      return (
        <FormDialog<{ email: string; role_id: string }>
          title={t("invite.title")}
          action={t("invite")}
          fieldOf={{
            "error.already_invited": "email",
            "error.already_member": "email",
            "error.more_rights_than_own": "role_id",
          }}
          submit={async (body) => {
            const made = await send(api.POST("/api/v1/invitations", { body }));
            open({ kind: "link", email: body.email.trim(), made });
          }}
          onClose={close}
        >
          <Form.Item
            name="email"
            label={t("email")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoFocus autoComplete="off" inputMode="email" />
          </Form.Item>
          <RoleField />
        </FormDialog>
      );
    case "link":
      return (
        <LinkDialog title={t("invite.link")} link={dialog.made.link} onClose={close}>
          <Typography.Text>
            {t(dialog.made.email_sent ? "invite.sent" : "invite.notSent", { email: dialog.email })}
          </Typography.Text>
          <Typography.Text>{t("invite.valid")}</Typography.Text>
        </LinkDialog>
      );
    case "renew":
    case "withdraw": {
      const { id, email } = dialog.invitation;
      const params = { path: { invitation_id: id } };
      const renew = async () => {
        const made = await send(
          api.POST("/api/v1/invitations/{invitation_id}/renew", { params }),
        );
        open({ kind: "link", email, made });
      };
      const withdraw = async () => {
        await send(api.DELETE("/api/v1/invitations/{invitation_id}", { params }));
        close();
      };
      return (
        <ConfirmDialog
          title={t(`members.${dialog.kind}.title`, { email })}
          action={t(`members.${dialog.kind}`)}
          danger={dialog.kind === "withdraw"}
          onConfirm={dialog.kind === "renew" ? renew : withdraw}
          onClose={close}
        >
          {t(`members.${dialog.kind}.text`)}
        </ConfirmDialog>
      );
    }
    case "role": {
      const { id, name, role } = dialog.member;
      return (
        <FormDialog<{ role_id: string }>
          title={t("members.role.title", { name })}
          action={t("members.role.save")}
          initialValues={{ role_id: role.id }}
          fieldOf={{ "error.more_rights_than_own": "role_id" }}
          submit={async (body) => {
            const params = { path: { member_id: id } };
            await send(api.PATCH("/api/v1/members/{member_id}", { params, body }));
            close();
          }}
          onClose={close}
        >
          <RoleField />
        </FormDialog>
      );
    }
    case "deactivate":
    case "activate":
    case "remove": {
      const { kind } = dialog;
      const { id, name } = dialog.member;
      const params = { path: { member_id: id } };
      return (
        <ConfirmDialog
          title={t(`members.${kind}.title`, { name })}
          action={t(`members.${kind}`)}
          danger={kind !== "activate"}
          onConfirm={async () => {
            if (kind === "remove") await send(api.DELETE("/api/v1/members/{member_id}", { params }));
            else {
              const body = { status: kind === "activate" ? "active" : "inactive" } as const;
              await send(api.PATCH("/api/v1/members/{member_id}", { params, body }));
            }
            close();
          }}
          onClose={close}
        >
          {t(`members.${kind}.text`)}
        </ConfirmDialog>
      );
    }
  }
}

function RoleField() {
  const t = useT();
  const roles = useAssignableRoles(true);
  return (
    <QueryView query={roles}>
      {(found) => (
        <Form.Item
          name="role_id"
          label={t("role")}
          extra={t("role.assignable")}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("required") }]}
        >
          <Select options={found.map((role) => ({ value: role.id, label: roleName(t, role) }))} />
        </Form.Item>
      )}
    </QueryView>
  );
}
