import { call } from "@mrp/api-client";
import { DecimalField, useDecimal } from "@mrp/ui";
import { Button, Form, Input, Select, Typography } from "antd";

import { PercentField, RecordSelect } from "../../components/fields";
import { MOST_QUANTITIES } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import { ItemLinks, pieces, type LineItem } from "./InquiryLines";
import { newOffer, type Calculation, type QuotationValues } from "./quotationFields";

/** What is offered, with up to five quantities of each and a price for each (FR-INQ-09). */
export function QuotationLineFields(props: {
  currency: string;
  calculation?: Calculation;
  known: Map<string, LineItem>;
  onItem: (item: LineItem) => void;
}) {
  const t = useT();
  const units = useUnits();
  return (
    <Form.Item label={t("quotation.lines")}>
      <Form.List name="lines">
        {(fields, { add, remove, move }, { errors }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <fieldset key={key} className="address">
                <legend>{t("inquiry.line.n", { n: index + 1 })}</legend>
                <OneOffer {...props} index={index} units={units.data ?? []} />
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
            <Form.ErrorList errors={errors} />
            {fields.length < 100 && (
              <Button type="dashed" onClick={() => add(newOffer(pieces(units.data)))}>
                {t("inquiry.line.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneOffer(props: {
  index: number;
  currency: string;
  calculation?: Calculation;
  known: Map<string, LineItem>;
  units: { id: string; name: string }[];
  onItem: (item: LineItem) => void;
}) {
  const { index, currency, calculation, known, units, onItem } = props;
  const t = useT();
  const { api, key } = useCompany();
  const form = Form.useFormInstance<QuotationValues>();
  const itemId = Form.useWatch(["lines", index, "item_id"], form) as string | null | undefined;
  const item = itemId ? known.get(itemId) : undefined;
  const find = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  /** The unit of a line is that of its item, and its name says what is offered. */
  const use = (chosen: LineItem) => {
    onItem(chosen);
    form.setFieldValue(["lines", index, "unit_id"], chosen.unit_id);
    const description = form.getFieldValue(["lines", index, "description"]) as string;
    if (!description?.trim()) form.setFieldValue(["lines", index, "description"], chosen.name);
  };
  return (
    <>
      <Form.Item
        name={[index, "description"]}
        label={t("inquiry.requirement")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={2000} />
      </Form.Item>
      <div className="address__fields">
        <Form.Item name={[index, "item_id"]} label={t("log.kind.item")}>
          <RecordSelect
            queryKey={key("items", "any")}
            find={find}
            record={item}
            onChosen={use}
            allowClear
          />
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
        <PercentField name={[index, "discount"]} label={t("quotation.lineDiscount")} />
      </div>
      {item && <ItemLinks item={item} />}
      <Form.List
        name={[index, "prices"]}
        rules={[
          {
            validator: (_, prices?: { quantity?: string }[]) => {
              const all = (prices ?? []).map((one) => Number(one?.quantity ?? ""));
              return new Set(all).size === all.length
                ? Promise.resolve()
                : Promise.reject(new Error(t("inquiry.quantities.twice")));
            },
          },
        ]}
      >
        {(prices, { add, remove }, { errors }) => (
          <>
            {prices.map(({ key: id, name: n }) => (
              <div key={id} className="offer-price">
                <DecimalField
                  name={[n, "quantity"]}
                  label={t("quotation.quantity", { n: n + 1 })}
                  required="positive"
                />
                <DecimalField
                  name={[n, "price"]}
                  label={t("quotation.price", { n: n + 1 })}
                  unit={currency}
                />
                <CalculatedPrice price={calculation?.lines[index]?.prices[n]} currency={currency} />
                {prices.length > 1 && (
                  <Button
                    type="text"
                    aria-label={t("quotation.quantity.remove", { n: n + 1 })}
                    onClick={() => remove(n)}
                  >
                    ×
                  </Button>
                )}
              </div>
            ))}
            <Form.ErrorList errors={errors} />
            {prices.length < MOST_QUANTITIES && (
              <Button
                size="small"
                type="dashed"
                className="offer-price__add"
                onClick={() => add({ quantity: "", price: "" })}
              >
                {t("quotation.quantity.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </>
  );
}

function CalculatedPrice(props: {
  price?: Calculation["lines"][number]["prices"][number];
  currency: string;
}) {
  const { price, currency } = props;
  const t = useT();
  const decimal = useDecimal();
  if (!price) return <div className="offer-price__sums" />;
  const { amount, unit_cost, cost_complete, margin, suggested, lead_time_days } = price;
  const days = { days: lead_time_days ?? 0 };
  return (
    <div className="offer-price__sums" role="status">
      <strong>{amount == null ? "–" : `${decimal(amount, 2)} ${currency}`}</strong>
      {"unit_cost" in price && (
        <Typography.Text type="secondary">
          {unit_cost == null
            ? t("quotation.cost.unknown")
            : t(cost_complete ? "quotation.cost" : "quotation.cost.incomplete", {
                cost: decimal(unit_cost, 2),
              })}
          {margin != null && ` · ${t("quotation.margin", { margin })}`}
          {suggested != null && ` · ${t("quotation.suggested", { price: decimal(suggested, 2) })}`}
          {lead_time_days != null &&
            ` · ${t(price.lead_time_complete ? "quotation.leadTime" : "quotation.leadTime.least", days)}`}
          {price.without_routing && ` · ${t("quotation.withoutWork")}`}
        </Typography.Text>
      )}
    </div>
  );
}
