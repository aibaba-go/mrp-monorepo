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
import { Button, Form, Input, Table } from "antd";

import { RecordDialog } from "../../components/RecordDialog";
import { RowActions } from "../../components/RowActions";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Unit } from "./fields";
import { useUnits } from "./queries";
import "./UnitsPage.css";

type Schemas = components["schemas"];
type Conversion = Schemas["Conversion"];
type Dialog = { kind: "new" } | { kind: "edit" | "delete"; unit: Unit };
interface Values {
  name: string;
  conversions?: Conversion[];
}

/** PG-ITM-06 (FR-ITM-08). */
export function UnitsPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const units = useUnits();
  const decimal = useDecimal();
  const send = useSend(key("units"));
  const { dialog, open, close } = useDialog<Dialog>();
  const params = ({ id, version }: Unit) => ({
    path: { unit_id: id },
    header: { "if-match": `"${version}"` },
  });
  const unit = dialog && dialog.kind !== "new" ? dialog.unit : undefined;

  const line = (unit: string, { quantity, name }: Conversion) => (
    <div key={name}>
      {t("units.conversion", { unit })} {decimal(quantity)} {name}
    </div>
  );
  return (
    <>
      <PageHeader
        title={t("units")}
        actions={
          can("items:create") && (
            <Button type="primary" onClick={() => open({ kind: "new" })}>
              {t("unit.new")}
            </Button>
          )
        }
      />
      <QueryView query={units}>
        {(rows) => (
          <Table<Unit>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("name"), dataIndex: "name" },
              {
                title: t("units.conversions"),
                render: (_, { name, conversions }) => conversions.map((c) => line(name, c)),
              },
              {
                title: t("actions"),
                render: (_, row) => (
                  <RowActions
                    name={row.name}
                    onEdit={can("items:update") && (() => open({ kind: "edit", unit: row }))}
                    onDelete={can("items:delete") && (() => open({ kind: "delete", unit: row }))}
                  />
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && dialog.kind !== "delete" && (
        <RecordDialog<Unit, Values>
          title={t(unit ? "unit.edit" : "unit.new")}
          action={t("unit.save")}
          record={unit}
          valuesOf={({ name, conversions }) => ({ name, conversions })}
          clean={({ name, conversions = [] }) => ({
            name: name.trim(),
            conversions: conversions.map((c) => ({
              name: c.name.trim(),
              quantity: c.quantity.trim(),
            })),
          })}
          create={({ name, conversions = [] }, id) => {
            const params = { header: { "idempotency-key": id } };
            return send(api.POST("/api/v1/units", { params, body: { name, conversions } }));
          }}
          change={(record, changes) => {
            const body = changes as Schemas["UnitChange"];
            return send(api.PATCH("/api/v1/units/{unit_id}", { params: params(record), body }));
          }}
          read={() => call(api.GET("/api/v1/units"))}
          fields={{
            name: { label: t("name"), show: (name) => name },
            conversions: {
              label: t("units.conversions"),
              show: (conversions = []) =>
                conversions.length > 0 ? conversions.map((c) => line(unit?.name ?? "", c)) : "–",
            },
          }}
          onClose={close}
        >
          <Form.Item
            name="name"
            label={t("units.name")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={20} />
          </Form.Item>
          <Conversions />
        </RecordDialog>
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("unit.delete.title", { name: dialog.unit.name })}
          action={t("delete")}
          danger
          onConfirm={async () => {
            await send(api.DELETE("/api/v1/units/{unit_id}", { params: params(dialog.unit) }));
            close();
          }}
          onClose={close}
        >
          {t("unit.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

/** "1 l = 1000 ml", line by line. */
function Conversions() {
  const t = useT();
  const name = Form.useWatch("name") as string | undefined;
  return (
    <Form.Item label={t("units.conversions")}>
      <Form.List name="conversions">
        {(fields, { add, remove }, { errors }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <div key={key} className="conversion">
                {t("units.conversion", { unit: name || "…" })}
                <DecimalField
                  name={[index, "quantity"]}
                  label={t("units.quantity", { n: index + 1 })}
                  hideLabel
                  required="positive"
                  decimals={8}
                />
                <Form.Item
                  name={[index, "name"]}
                  validateTrigger="onSubmit"
                  rules={[{ required: true, whitespace: true, message: t("required") }]}
                >
                  <Input
                    aria-label={t("units.subunit", { n: index + 1 })}
                    autoComplete="off"
                    maxLength={20}
                  />
                </Form.Item>
                <Button
                  type="text"
                  aria-label={t("units.remove", { n: index + 1 })}
                  onClick={() => remove(index)}
                >
                  ×
                </Button>
              </div>
            ))}
            <Form.ErrorList errors={errors} />
            <Button type="dashed" onClick={() => add()}>
              {t("units.add")}
            </Button>
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}
