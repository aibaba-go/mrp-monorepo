import type { components } from "@mrp/api-client";
import {
  ConfirmDialog,
  DecimalField,
  FormDialog,
  PageHeader,
  QueryView,
  useDecimal,
  useDialog,
  useSend,
  useSubmissionKey,
} from "@mrp/ui";
import { Button, Form, Input, Table } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Unit } from "./fields";
import { useUnits } from "./queries";
import { RowActions } from "./RowActions";
import "./UnitsPage.css";

type Dialog = { kind: "new" } | { kind: "edit" | "delete"; unit: Unit };
interface Values {
  name: string;
  conversions?: components["schemas"]["Conversion"][];
}

/** PG-ITM-06 (FR-ITM-08). */
export function UnitsPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const units = useUnits();
  const decimal = useDecimal();
  const send = useSend(key("units"));
  const submissionKey = useSubmissionKey();
  const { dialog, open, close } = useDialog<Dialog>();
  const params = ({ id, version }: Unit) => ({
    path: { unit_id: id },
    header: { "if-match": `"${version}"` },
  });
  const unit = dialog && dialog.kind !== "new" ? dialog.unit : undefined;

  const save = async ({ name, conversions = [] }: Values) => {
    const body = {
      name,
      conversions: conversions.map((c) => ({ name: c.name, quantity: c.quantity.trim() })),
    };
    if (unit) await send(api.PATCH("/api/v1/units/{unit_id}", { params: params(unit), body }));
    else {
      const header = { "idempotency-key": submissionKey(body) };
      await send(api.POST("/api/v1/units", { params: { header }, body }));
    }
    close();
  };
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
                render: (_, { name, conversions }) =>
                  conversions.map((c) => (
                    <div key={c.name}>
                      {t("units.conversion", { unit: name })} {decimal(c.quantity)} {c.name}
                    </div>
                  )),
              },
              {
                title: t("actions"),
                render: (_, row) => (
                  <RowActions
                    name={row.name}
                    onEdit={() => open({ kind: "edit", unit: row })}
                    onDelete={() => open({ kind: "delete", unit: row })}
                  />
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && dialog.kind !== "delete" && (
        <FormDialog<Values>
          title={t(unit ? "unit.edit" : "unit.new")}
          action={t("unit.save")}
          initialValues={unit && { name: unit.name, conversions: unit.conversions }}
          submit={save}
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
        </FormDialog>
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
                  required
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
