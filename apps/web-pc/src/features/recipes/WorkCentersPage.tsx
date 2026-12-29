import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  DecimalField,
  PageHeader,
  QueryView,
  useDecimal,
  useDialog,
  useSend,
} from "@mrp/ui";
import { Button, Form, Input, Select, Table } from "antd";

import { RecordDialog } from "../../components/RecordDialog";
import { RowActions } from "../../components/RowActions";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Center } from "./fields";
import { useCenters } from "./queries";

type Schemas = components["schemas"];
type Dialog = { kind: "new" } | { kind: "edit" | "delete"; center: Center };
interface Values {
  code?: string;
  name: string;
  kind: Center["kind"];
  hourly_rate?: string;
}

/** PG-MFD-03 (FR-MFD-01). */
export function WorkCentersPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const decimal = useDecimal();
  const centers = useCenters();
  const send = useSend(key("work-centers"));
  const { dialog, open, close } = useDialog<Dialog>();
  const costs = can("costs:read");
  const mayRate = can("costs:update");
  const params = ({ id, version }: Center) => ({
    path: { center_id: id },
    header: { "if-match": `"${version}"` },
  });
  /** As the server takes it: an empty number is left out for a new one. */
  const bodyOf = (values: Partial<Values>) =>
    Object.fromEntries(
      Object.entries(values).map(([name, value]) => [name, value === "" ? null : value]),
    );
  return (
    <>
      <PageHeader
        title={t("centers")}
        actions={
          can("work_centers:create") && (
            <Button type="primary" onClick={() => open({ kind: "new" })}>
              {t("center.new")}
            </Button>
          )
        }
      />
      <QueryView query={centers}>
        {(rows) => (
          <Table<Center>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            locale={{ emptyText: t("centers.empty") }}
            columns={[
              { title: t("item.code"), dataIndex: "code" },
              { title: t("name"), dataIndex: "name" },
              { title: t("center.kind"), render: (_, row) => t(`center.kind.${row.kind}`) },
              ...(costs
                ? [
                    {
                      title: `${t("center.rate")} (THB)`,
                      align: "right" as const,
                      render: (_: unknown, { hourly_rate: rate }: Center) =>
                        rate == null ? "–" : decimal(rate, 2),
                    },
                  ]
                : []),
              {
                title: t("actions"),
                render: (_, row) => (
                  <RowActions
                    name={row.name}
                    onEdit={can("work_centers:update") && (() => open({ kind: "edit", center: row }))}
                    onDelete={
                      can("work_centers:delete") && (() => open({ kind: "delete", center: row }))
                    }
                  />
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && dialog.kind !== "delete" && (
        <RecordDialog<Center, Values>
          title={t(dialog.kind === "edit" ? "center.edit" : "center.new")}
          action={t("center.save")}
          record={dialog.kind === "edit" ? dialog.center : undefined}
          initialValues={{ kind: "work" }}
          valuesOf={({ code, name, kind, hourly_rate }) => ({
            ...{ code, name, kind },
            hourly_rate: hourly_rate ?? "",
          })}
          clean={({ code, name, kind, hourly_rate }) => ({
            ...(code?.trim() && { code: code.trim() }),
            name: name.trim(),
            kind,
            ...(kind === "wait"
              ? { hourly_rate: "" }
              : hourly_rate !== undefined && { hourly_rate: hourly_rate.trim() }),
          })}
          create={(values, id) => {
            const requested = { header: { "idempotency-key": id } };
            const body = bodyOf(values) as unknown as Schemas["NewWorkCenter"];
            return send(api.POST("/api/v1/work-centers", { params: requested, body }));
          }}
          change={(center, changes) =>
            send(
              api.PATCH("/api/v1/work-centers/{center_id}", {
                params: params(center),
                body: bodyOf(changes) as Schemas["WorkCenterChange"],
              }),
            )
          }
          read={() => call(api.GET("/api/v1/work-centers"))}
          fields={{
            code: { label: t("item.code"), show: (code) => code },
            name: { label: t("name"), show: (name) => name },
            kind: { label: t("center.kind"), show: (kind) => t(`center.kind.${kind}`) },
            hourly_rate: { label: t("center.rate"), show: (rate) => rate || "–" },
          }}
          onClose={close}
        >
          <CenterFields isNew={dialog.kind === "new"} costs={costs || mayRate} mayRate={mayRate} />
        </RecordDialog>
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("unit.delete.title", { name: dialog.center.name })}
          action={t("delete")}
          danger
          onConfirm={async () => {
            const { center } = dialog;
            await send(
              api.DELETE("/api/v1/work-centers/{center_id}", { params: params(center) }),
            );
            close();
          }}
          onClose={close}
        >
          {t("center.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

function CenterFields({ isNew, costs, mayRate }: Record<"isNew" | "costs" | "mayRate", boolean>) {
  const t = useT();
  const kind = (Form.useWatch("kind") as Center["kind"] | undefined) ?? "work";
  return (
    <>
      <Form.Item
        name="name"
        label={t("name")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={100} />
      </Form.Item>
      <Form.Item
        name="code"
        label={t("item.code")}
        extra={isNew ? t("item.code.hint") : undefined}
        validateTrigger="onSubmit"
        rules={isNew ? [] : [{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={60} />
      </Form.Item>
      <Form.Item name="kind" label={t("center.kind")} extra={t(`center.kind.${kind}.hint`)}>
        <Select
          options={(["work", "wait"] as const).map((value) => ({
            value,
            label: t(`center.kind.${value}`),
          }))}
        />
      </Form.Item>
      {costs && kind === "work" && (
        <DecimalField
          name="hourly_rate"
          label={t("center.rate")}
          extra={t("center.rate.hint")}
          unit={t("center.rate.unit")}
          disabled={!mayRate}
        />
      )}
    </>
  );
}
