import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  EmailField,
  FormDialog,
  LinkDialog,
  PageHeader,
  QueryView,
  StatusTag,
  useDialog,
} from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Form, Input, Space, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { api } from "../../services";

type Schemas = components["schemas"];
type Company = Schemas["Company"];
type RowDialog = { kind: "invite" | "suspend" | "resume"; company: Company };
type Dialog =
  | RowDialog
  | { kind: "create" }
  | { kind: "link"; email: string; made: Schemas["InvitationLink"] };

const COMPANIES = ["companies"];
const IN_THAILAND = new Intl.DateTimeFormat("sv-SE", {
  dateStyle: "short", // 2026-12-31
  timeZone: "Asia/Bangkok",
});

function actionsOf(company: Company): RowDialog[] {
  return [
    ...(company.administrator_joined ? [] : [{ kind: "invite", company } as const]),
    { kind: company.status === "active" ? "suspend" : "resume", company },
  ];
}

/** PG-ADM-02: the customers' companies, without any of their data (FR-ADM-06, 05). */
export function CompaniesPage() {
  const t = useT();
  const { dialog, open, close } = useDialog<Dialog>();
  const companies = useQuery({
    queryKey: COMPANIES,
    queryFn: () => call(api.GET("/api/v1/admin/companies")),
  });
  return (
    <>
      <PageHeader
        title={t("companies")}
        actions={
          <Button type="primary" onClick={() => open({ kind: "create" })}>
            {t("create")}
          </Button>
        }
      />
      <QueryView query={companies}>
        {(rows) => (
          <Table<Company>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            locale={{ emptyText: t("companies.none") }}
            columns={[
              { title: t("name"), dataIndex: "name" },
              {
                title: t("status"),
                render: (_, { status }) => (
                  <StatusTag tone={status === "active" ? "success" : "neutral"}>
                    {t(`status.${status}`)}
                  </StatusTag>
                ),
              },
              {
                title: t("opened"),
                render: (_, { created_at }) => IN_THAILAND.format(new Date(created_at)),
              },
              {
                title: t("administrator"),
                render: (_, row) =>
                  t(row.administrator_joined ? "administrator.joined" : "administrator.waiting"),
              },
              {
                title: t("actions"),
                render: (_, row) => (
                  <Space size={4} wrap>
                    {actionsOf(row).map((action) => (
                      <Button
                        key={action.kind}
                        size="small"
                        aria-label={`${t(action.kind)}: ${row.name}`}
                        onClick={() => open(action)}
                      >
                        {t(action.kind)}
                      </Button>
                    ))}
                  </Space>
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && <CompanyDialog dialog={dialog} open={open} close={close} />}
    </>
  );
}

function CompanyDialog(props: {
  dialog: Dialog;
  open: (dialog: Dialog) => void;
  close: () => void;
}) {
  const { dialog, open, close } = props;
  const t = useT();
  const queryClient = useQueryClient();
  /** The list is read again also after a refusal: somebody else may have changed it. */
  const send = async <T,>(request: Parameters<typeof call<T>>[0]): Promise<T> => {
    try {
      return await call(request);
    } finally {
      await queryClient.invalidateQueries({ queryKey: COMPANIES });
    }
  };

  switch (dialog.kind) {
    case "create":
      return (
        <FormDialog<{ name: string; administrator_email: string }>
          key="create"
          title={t("create.title")}
          action={t("create")}
          submit={async (body) => {
            const { invitation } = await send(api.POST("/api/v1/admin/companies", { body }));
            open({ kind: "link", email: body.administrator_email.trim(), made: invitation });
          }}
          onClose={close}
        >
          <Form.Item
            name="name"
            label={t("create.name")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoFocus autoComplete="off" maxLength={100} />
          </Form.Item>
          <EmailField name="administrator_email" label={t("administrator.email")} />
        </FormDialog>
      );
    case "invite": {
      const { id, name } = dialog.company;
      return (
        <FormDialog<{ email: string }>
          key="invite"
          title={t("invite.title", { name })}
          action={t("invite")}
          submit={async (body) => {
            const params = { path: { company_id: id } };
            const made = await send(
              api.POST("/api/v1/admin/companies/{company_id}/invitation", { params, body }),
            );
            open({ kind: "link", email: body.email.trim(), made });
          }}
          onClose={close}
        >
          <Typography.Paragraph type="secondary">{t("invite.text")}</Typography.Paragraph>
          <EmailField name="email" label={t("administrator.email")} autoFocus />
        </FormDialog>
      );
    }
    case "link":
      return (
        <LinkDialog title={t("link.title")} link={dialog.made.link} onClose={close}>
          <Typography.Text>
            {t(dialog.made.email_sent ? "link.sent" : "link.notSent", { email: dialog.email })}
          </Typography.Text>
          <Typography.Text>{t("link.valid")}</Typography.Text>
        </LinkDialog>
      );
    case "suspend":
    case "resume": {
      const { kind } = dialog;
      const { id, name } = dialog.company;
      return (
        <ConfirmDialog
          title={t(`${kind}.title`, { name })}
          action={t(kind)}
          danger={kind === "suspend"}
          onConfirm={async () => {
            await send(
              api.POST(`/api/v1/admin/companies/{company_id}/${kind}`, {
                params: { path: { company_id: id } },
              }),
            );
            close();
          }}
          onClose={close}
        >
          {t(`${kind}.text`)}
        </ConfirmDialog>
      );
    }
  }
}
