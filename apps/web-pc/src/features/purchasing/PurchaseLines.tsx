import { call } from "@mrp/api-client";
import { DecimalField, useDay, useDecimal } from "@mrp/ui";
import { Button, Form, Input, Select } from "antd";

import { RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import { newPurchaseLine, type PurchaseLine, type PurchaseValues } from "./orderFields";

export interface PurchaseItem {
  id: string;
  code: string;
  name: string;
  unit_id: string;
}

interface Props {
  vendorId: string;
  currency: string;
  /** Of what is in the form now. */
  amounts?: (string | null)[];
  known: Map<string, PurchaseItem>;
  /** As they are saved. */
  saved: PurchaseLine[];
  onItem: (item: PurchaseItem) => void;
}

/** What is ordered (FR-PUR-02). What was received is only shown. */
export function PurchaseLineFields(props: Props) {
  const t = useT();
  const units = useUnits();
  const pieces = units.data?.find(({ name }) => name === "pcs")?.id;
  return (
    <Form.Item label={t("order.lines")}>
      <Form.List name="lines">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <OneLine
                key={key}
                {...props}
                index={index}
                units={units.data ?? []}
                onRemove={() => remove(index)}
              />
            ))}
            {fields.length < 100 && (
              <Button type="dashed" onClick={() => add(newPurchaseLine(pieces))}>
                {t("inquiry.line.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneLine(
  props: Props & {
    index: number;
    units: { id: string; name: string }[];
    onRemove: () => void;
  },
) {
  const { index, vendorId, currency, amounts, known, saved, units, onItem, onRemove } = props;
  const t = useT();
  const decimal = useDecimal();
  const day = useDay();
  const { api, key } = useCompany();
  const form = Form.useFormInstance<PurchaseValues>();
  const at = (field: string) => ["lines", index, field] as ["lines", number, "price"];
  const itemId = Form.useWatch(at("item_id"), form) as string | null | undefined;
  const lineId = Form.useWatch(at("id"), form) as string | undefined;
  const vendorUnit = Form.useWatch(at("vendor_unit"), form) as string | undefined;
  const unitId = Form.useWatch(at("unit_id"), form) as string | undefined;
  const item = itemId ? known.get(itemId) : undefined;
  const received = saved.find(({ id, received_at }) => id === lineId && received_at != null);
  const amount = amounts?.[index];
  const unit = units.find(({ id }) => id === unitId)?.name ?? "";

  const find = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  /** The item brings its name, and the terms of the vendor the rest (BR-PUR-002 to 004). */
  const use = async (chosen: PurchaseItem) => {
    onItem(chosen);
    const typed = ((form.getFieldValue(at("quantity")) as string) ?? "").trim();
    form.setFieldValue(at("unit_id"), chosen.unit_id);
    const description = form.getFieldValue(at("description")) as string;
    if (!description?.trim() || (item && description === item.name))
      form.setFieldValue(at("description"), chosen.name);
    const needed = Number(typed) > 0 ? typed : undefined;
    const query = { vendor_id: vendorId, item_id: chosen.id, needed };
    const found = await call(api.GET("/api/v1/purchase-orders/proposal", { params: { query } }));
    if (form.getFieldValue(at("item_id")) !== chosen.id) return; // another one meanwhile
    form.setFieldValue(at("vendor_part_no"), found.vendor_part_no ?? "");
    form.setFieldValue(at("vendor_unit"), found.vendor_unit ?? "");
    form.setFieldValue(at("conversion"), found.conversion);
    form.setFieldValue(at("price"), found.price ?? "");
    form.setFieldValue(at("expected_on"), found.expected_on);
    // without a quantity only a minimum is worth proposing
    if (needed || found.quantity !== "1") form.setFieldValue(at("quantity"), found.quantity);
  };
  const hidden = (fields: string[]) =>
    fields.map((field) => (
      <Form.Item key={field} name={[index, field]} hidden>
        <Input />
      </Form.Item>
    ));
  const legend = t("inquiry.line.n", { n: index + 1 });
  if (received)
    return (
      <fieldset className="address">
        <legend>{legend}</legend>
        {hidden(Object.keys(newPurchaseLine()).concat("id", "item_id"))}
        <p>
          {received.description}: {decimal(received.quantity)}{" "}
          {received.vendor_unit ?? received.unit_name} ·{" "}
          {t("purchase.receivedOn", { day: day(received.received_at!) })}
          {amount != null && ` · ${decimal(amount, 2)} ${currency}`}
        </p>
      </fieldset>
    );
  return (
    <fieldset className="address">
      <legend>{legend}</legend>
      {hidden(["id"])}
      <div className="address__fields">
        <Form.Item name={[index, "item_id"]} label={t("log.kind.item")}>
          <RecordSelect
            queryKey={key("items", "any")}
            find={find}
            record={item}
            onChosen={(chosen) => void use(chosen)}
            allowClear
          />
        </Form.Item>
        <DecimalField name={[index, "quantity"]} label={t("stock.quantity")} required="positive" />
        <DecimalField name={[index, "price"]} label={t("quotation.unitPrice")} unit={currency} />
        <Form.Item name={[index, "expected_on"]} label={t("purchase.line.expectedOn")}>
          <Input type="date" min="2000-01-01" max="2999-12-31" />
        </Form.Item>
        <Form.Item name={[index, "vendor_part_no"]} label={t("purchase.partNo")}>
          <Input autoComplete="off" maxLength={100} />
        </Form.Item>
        <Form.Item
          name={[index, "unit_id"]}
          label={t("item.unit")}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("required") }]}
        >
          <Select
            options={units.map(({ id, name }) => ({ value: id, label: name }))}
            {...(itemId && { disabled: true })}
          />
        </Form.Item>
        <Form.Item name={[index, "vendor_unit"]} label={t("purchase.vendorUnit")}>
          <Input autoComplete="off" maxLength={50} />
        </Form.Item>
        {vendorUnit?.trim() && (
          <DecimalField
            name={[index, "conversion"]}
            label={t("purchase.conversion", { unit: vendorUnit.trim() })}
            unit={unit}
            decimals={8}
            required="positive"
          />
        )}
      </div>
      <Form.Item
        name={[index, "description"]}
        label={t("inquiry.requirement")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 1, maxRows: 12 }} maxLength={2000} />
      </Form.Item>
      <div className="purchase-line__facts">
        <Button size="small" onClick={onRemove}>
          {t("inquiry.line.remove", { n: index + 1 })}
        </Button>
        <strong role="status">{amount == null ? "–" : `${decimal(amount, 2)} ${currency}`}</strong>
      </div>
    </fieldset>
  );
}
