import { call, type components } from "@mrp/api-client";
import { ConfirmDialog, PageHeader, QueryView, useDialog, useSend } from "@mrp/ui";
import { Button, Form, Input, Table } from "antd";
import { Link } from "react-router";

import { RecordDialog } from "../../components/RecordDialog";
import { RowActions } from "../../components/RowActions";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { STOCK, useLocations, type Location } from "./fields";

interface Values {
  code: string;
  notes: string;
}
type Dialog = { kind: "new" } | { kind: "edit" | "delete"; place: Location };

/** PG-INV-07 (FR-INV-16). */
export function LocationsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const places = useLocations();
  const send = useSend(key(STOCK));
  const { dialog, open, close } = useDialog<Dialog>();
  const params = ({ id, version }: Location) => ({
    path: { location_id: id },
    header: { "if-match": `"${version}"` },
  });
  const bodyOf = (values: Partial<Values>) => ({
    ...values,
    ...(values.notes !== undefined && { notes: values.notes || null }),
  });
  return (
    <>
      <PageHeader
        title={t("locations")}
        actions={
          can("stock:create") && (
            <Button type="primary" onClick={() => open({ kind: "new" })}>
              {t("location.new")}
            </Button>
          )
        }
      />
      <QueryView query={places}>
        {(rows) => (
          <Table<Location>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("item.code"), dataIndex: "code" },
              { title: t("item.notes"), render: (_, { notes }) => notes ?? "–" },
              {
                title: t("location.lots"),
                align: "right",
                render: (_, { id, lots }) =>
                  lots ? <Link to={path(`/lots?location_id=${id}`)}>{lots}</Link> : 0,
              },
              {
                title: t("actions"),
                render: (_, place) => (
                  <RowActions
                    name={place.code}
                    onEdit={can("stock:update") && (() => open({ kind: "edit", place }))}
                    onDelete={can("stock:delete") && (() => open({ kind: "delete", place }))}
                  />
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && dialog.kind !== "delete" && (
        <RecordDialog<Location, Values>
          title={t(dialog.kind === "edit" ? "location.edit" : "location.new")}
          action={t("location.save")}
          record={dialog.kind === "edit" ? dialog.place : undefined}
          valuesOf={({ code, notes }) => ({ code, notes: notes ?? "" })}
          clean={({ code, notes }) => ({ code: code.trim(), notes: notes?.trim() ?? "" })}
          create={(values, id) => {
            const body = bodyOf(values) as components["schemas"]["NewLocation"];
            const requested = { header: { "idempotency-key": id } };
            return send(api.POST("/api/v1/locations", { params: requested, body }));
          }}
          change={(place, changes) => {
            const body = bodyOf(changes) as components["schemas"]["LocationChange"];
            return send(
              api.PATCH("/api/v1/locations/{location_id}", { params: params(place), body }),
            );
          }}
          read={() => call(api.GET("/api/v1/locations"))}
          fields={{
            code: { label: t("item.code"), show: (code) => code },
            notes: { label: t("item.notes"), show: (notes) => notes || "–" },
          }}
          onClose={close}
        >
          <Form.Item
            name="code"
            label={t("item.code")}
            extra={t("location.code.hint")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={60} />
          </Form.Item>
          <Form.Item name="notes" label={t("item.notes")}>
            <Input autoComplete="off" maxLength={500} />
          </Form.Item>
        </RecordDialog>
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("location.delete.title", { name: dialog.place.code })}
          action={t("delete")}
          danger
          onConfirm={async () => {
            await send(
              api.DELETE("/api/v1/locations/{location_id}", { params: params(dialog.place) }),
            );
            close();
          }}
          onClose={close}
        >
          {t("location.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
}
