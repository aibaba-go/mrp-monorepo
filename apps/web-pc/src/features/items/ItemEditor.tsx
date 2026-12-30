import { call } from "@mrp/api-client";
import { ConfirmDialog, DecimalField, StatusTag, useDecimal } from "@mrp/ui";
import { Button, Checkbox, Form, Input, Select } from "antd";
import { useNavigate } from "react-router";

import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { StockOfItem } from "../inventory";
import { PurchaseTermsOfItem } from "../purchasing";
import { RecipesOfItem } from "../recipes";
import {
  clean,
  CURRENCY,
  EMPTY,
  ITEM_FIELDS,
  newItem,
  valuesOf,
  type Group,
  type Item,
  type Unit,
  type Values,
} from "./fields";

const params = ({ id, version }: EditedRecord) => ({
  path: { item_id: id },
  header: { "if-match": `"${version}"` },
});

/** An item, or a new one, which may begin as a copy of `original`. */
export function ItemEditor(props: {
  item?: Item;
  original?: Item;
  groups: Group[];
  units: Unit[];
}) {
  const { original, groups, units } = props;
  const t = useT();
  const decimal = useDecimal();
  const { api, can, path } = useCompany();
  const navigate = useNavigate();
  const editor = useRecordEditor<Item, Values>({
    record: props.item,
    initial: () => ({
      ...EMPTY,
      // the only group there is needs no choice
      group_id: groups.length === 1 ? groups[0]!.id : undefined,
      ...(original && {
        ...valuesOf(original),
        code: "",
        barcode: "",
        draft: original.state === "draft",
      }),
    }),
    valuesOf,
    clean,
    list: "items",
    dependents: ["purchase-terms"],
    saved: t("item.saved"),
    requests: {
      read: (id) => call(api.GET("/api/v1/items/{item_id}", { params: { path: { item_id: id } } })),
      create: (values, submissionKey) => {
        const body = newItem(values);
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/items", { params: { header }, body }));
      },
      change: (item, body) =>
        call(api.PATCH("/api/v1/items/{item_id}", { params: params(item), body })),
      remove: (item) => call(api.DELETE("/api/v1/items/{item_id}", { params: params(item) })),
      restore: (item) =>
        call(api.POST("/api/v1/items/{item_id}/restore", { params: params(item) })),
    },
  });
  const { base, initial, form, changed, editable, dialog, open, close } = editor;
  const source = Form.useWatch("source", form) ?? initial.source;
  const isStocked = Form.useWatch("is_stocked", form) ?? initial.is_stocked;
  const unitId = Form.useWatch("unit_id", form) ?? initial.unit_id;
  const unit = units.find(({ id }) => id === unitId)?.name;
  const mayPrice = can("prices:update");

  const words = (field: string, value: unknown, theirs: Item): string => {
    if (value == null || value === "") return "–";
    if (typeof value === "boolean") return t(value ? "yes" : "no");
    const text = String(value);
    if (field === "source") return t(`item.source.${text as Item["source"]}`);
    if (field === "state") return t(`item.state.${text as Item["state"]}`);
    if (field === "group_id") return groups.find(({ id }) => id === text)?.name ?? theirs.group_name;
    if (field === "unit_id") return units.find(({ id }) => id === text)?.name ?? theirs.unit_name;
    if (field === "selling_price") return decimal(text, 2);
    return text;
  };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="item"
        tag={
          base?.state === "draft" && (
            <StatusTag tone="warning">{t("item.state.draft")}</StatusTag>
          )
        }
        actions={
          <>
            {base?.state === "draft" && editable && (
              <Button
                disabled={changed}
                title={changed ? t("item.saveFirst") : undefined}
                onClick={() => open({ kind: "activate" })}
              >
                {t("item.activate")}
              </Button>
            )}
            {can("items:create") && (
              <Button onClick={() => void navigate(path(`/items/new?copy=${base!.id}`))}>
                {t("item.copy")}
              </Button>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(ITEM_FIELDS[name.replace("_id", "") as keyof typeof ITEM_FIELDS]),
          text: words(name, value, theirs),
        })}
        compared={(item) => ({ ...valuesOf(item), state: item.state })}
      >
        <div className="record-form__columns">
          <div>
            <Form.Item
              name="name"
              label={t("item.name")}
              validateTrigger="onSubmit"
              rules={[{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoFocus={!base} autoComplete="off" maxLength={200} />
            </Form.Item>
            <Form.Item
              name="code"
              label={t("item.code")}
              extra={base ? undefined : t("item.code.hint")}
              validateTrigger="onSubmit"
              rules={base && [{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoComplete="off" maxLength={60} />
            </Form.Item>
            <ChoiceField name="group_id" label={t("item.group")} choices={groups} />
            <ChoiceField name="unit_id" label={t("item.unit")} choices={units} />
            <Form.Item name="source" label={t("item.source")}>
              <Select
                options={(["made", "purchased"] as const).map((value) => ({
                  value,
                  label: t(`item.source.${value}`),
                }))}
              />
            </Form.Item>
            {!base && (
              <Form.Item name="draft" valuePropName="checked" extra={t("item.draft.hint")}>
                <Checkbox>{t("item.draft")}</Checkbox>
              </Form.Item>
            )}
          </div>
          <div>
            <Form.Item name="is_sellable" valuePropName="checked">
              <Checkbox>{t("item.isSellable")}</Checkbox>
            </Form.Item>
            {(base ? can("prices:read") : mayPrice) && (
              <DecimalField
                name="selling_price"
                label={t("item.price")}
                unit={unit ? `${CURRENCY} / ${unit}` : CURRENCY}
                disabled={!mayPrice}
              />
            )}
            <Form.Item name="is_stocked" valuePropName="checked">
              <Checkbox>{t("item.isStocked")}</Checkbox>
            </Form.Item>
            {isStocked && (
              <DecimalField
                name="reorder_point"
                label={t("item.reorderPoint")}
                extra={t("item.reorderPoint.hint")}
                unit={unit}
              />
            )}
            {source === "made" && (
              <>
                <DecimalField
                  name="min_production_quantity"
                  label={t("item.minProduction")}
                  unit={unit}
                />
                <Form.Item name="separate_order" valuePropName="checked">
                  <Checkbox>{t("item.separateOrder")}</Checkbox>
                </Form.Item>
              </>
            )}
            <Form.Item name="barcode" label={t("item.barcode")}>
              <Input autoComplete="off" maxLength={20} />
            </Form.Item>
          </div>
        </div>
        <Form.Item name="notes" label={t("item.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
      </RecordPage>
      {base && can("stock:read") && <StockOfItem item={base} />}
      {base && <RecipesOfItem item={base} />}
      {base && can("vendors:read") && <PurchaseTermsOfItem item={base} />}
      {dialog?.kind === "activate" && (
        <ConfirmDialog
          title={t("item.active.title", { name: base!.name })}
          action={t("item.activate")}
          onConfirm={() =>
            editor.orConflict({}, async () => {
              await editor.patch(base!, { state: "active" });
              close();
            })
          }
          onClose={close}
        >
          {t("item.active.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

function ChoiceField(props: {
  name: "group_id" | "unit_id";
  label: string;
  choices: { id: string; name: string }[];
}) {
  const t = useT();
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      validateTrigger="onSubmit"
      rules={[{ required: true, message: t("required") }]}
    >
      <Select
        showSearch
        optionFilterProp="label"
        options={props.choices.map(({ id, name }) => ({ value: id, label: name }))}
      />
    </Form.Item>
  );
}
