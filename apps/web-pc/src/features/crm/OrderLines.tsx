import { call, type components } from "@mrp/api-client";
import { DecimalField, useDecimal } from "@mrp/ui";
import { Button, Form, Input, Select } from "antd";
import { useEffect, useRef } from "react";

import { PercentField, RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import { ItemLinks, pieces, type LineItem } from "./InquiryLines";
import { LineBom } from "./OrderContent";
import { newOrderLine, type OrderLine, type OrderValues } from "./orderFields";

interface Props {
  currency: string;
  /** Of what is in the form now. */
  amounts?: (string | null)[];
  known: Map<string, LineItem>;
  /** As they are saved. */
  saved: OrderLine[];
  onItem: (item: LineItem) => void;
}

/** What the customer gets (FR-SAL-01). */
export function OrderLineFields(props: Props) {
  const t = useT();
  const units = useUnits();
  return (
    <Form.Item label={t("order.lines")}>
      <Form.List name="lines">
        {(fields, { add, remove, move }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <fieldset key={key} className="address">
                <legend>{t("inquiry.line.n", { n: index + 1 })}</legend>
                <OneLine {...props} index={index} units={units.data ?? []} />
                <Button size="small" onClick={() => remove(index)}>
                  {t("inquiry.line.remove", { n: index + 1 })}
                </Button>{" "}
                {index > 0 && (
                  <Button size="small" onClick={() => move(index, index - 1)}>
                    {t("quotation.line.up", { n: index + 1 })}
                  </Button>
                )}
              </fieldset>
            ))}
            {fields.length < 100 && (
              <Button type="dashed" onClick={() => add(newOrderLine(pieces(units.data)))}>
                {t("inquiry.line.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneLine(props: Props & { index: number; units: { id: string; name: string }[] }) {
  const { index, currency, amounts, known, saved, units, onItem } = props;
  const t = useT();
  const decimal = useDecimal();
  const { api, key } = useCompany();
  const form = Form.useFormInstance<OrderValues>();
  const at = (field: string) => ["lines", index, field] as ["lines", number, "price"];
  const itemId = Form.useWatch(at("item_id"), form) as string | null | undefined;
  const lineId = Form.useWatch(at("id"), form) as string | undefined;
  const item = itemId ? known.get(itemId) : undefined;
  const line = saved.find((one) => one.id === lineId && one.item_id === itemId);
  const amount = amounts?.[index];
  // The price that the page has filled in: another item may replace it, but not one typed.
  const filled = useRef<string>(undefined);
  useEffect(() => {
    // the prices of items are in THB
    if (currency === "THB" || !filled.current) return;
    if (form.getFieldValue(["lines", index, "price"]) === filled.current)
      form.setFieldValue(["lines", index, "price"], "");
    filled.current = "";
  }, [currency]); // eslint-disable-line react-hooks/exhaustive-deps -- only when it changes

  const find = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50, is_sellable: true };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  /** The item brings its unit, its name and its price. */
  const use = (chosen: components["schemas"]["ItemSummary"]) => {
    onItem(chosen);
    form.setFieldValue(at("unit_id"), chosen.unit_id);
    const description = form.getFieldValue(at("description")) as string;
    if (!description?.trim() || (item && description === item.name))
      form.setFieldValue(at("description"), chosen.name);
    const price = form.getFieldValue(at("price")) as string;
    if (!price?.trim() || price === filled.current) {
      filled.current = (currency === "THB" && chosen.selling_price) || "";
      form.setFieldValue(at("price"), filled.current);
    }
  };
  return (
    <>
      <Form.Item name={[index, "id"]} hidden>
        <Input />
      </Form.Item>
      <div className="address__fields">
        <Form.Item name={[index, "item_id"]} label={t("log.kind.item")}>
          <RecordSelect
            queryKey={key("items", "sellable")}
            find={find}
            record={item}
            onChosen={use}
            allowClear
          />
        </Form.Item>
        <DecimalField name={[index, "quantity"]} label={t("stock.quantity")} required="positive" />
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
        <DecimalField name={[index, "price"]} label={t("quotation.unitPrice")} unit={currency} />
        <PercentField name={[index, "discount"]} label={t("quotation.lineDiscount")} />
        <Form.Item name={[index, "deliver_on"]} label={t("order.line.deliverOn")}>
          <Input type="date" min="2000-01-01" max="2999-12-31" />
        </Form.Item>
      </div>
      <Form.Item
        name={[index, "description"]}
        label={t("inquiry.requirement")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 1, maxRows: 12 }} maxLength={2000} />
      </Form.Item>
      <div className="order-line__facts">
        <div>
          {item && <ItemLinks item={item} />}
          {line && <LineBom line={line} />}
        </div>
        <strong role="status">{amount == null ? "–" : `${decimal(amount, 2)} ${currency}`}</strong>
      </div>
    </>
  );
}
