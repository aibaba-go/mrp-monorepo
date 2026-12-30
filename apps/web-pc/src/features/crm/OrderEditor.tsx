import { call } from "@mrp/api-client";
import { ConfirmDialog, dayFromToday, ErrorAlert, useDecimal, useDialog, useSubmit } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, AutoComplete, Button, Form, Input, Select, Space } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { DocumentTotals } from "../../components/DocumentTotals";
import { PercentField } from "../../components/fields";
import { CurrencyField, PaymentFields } from "../../components/party";
import { PdfButton } from "../../components/PdfButton";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import { Comparison, FeedbackOfOrder, ReplacementFor } from "../feedback";
import { ShipmentsOfOrder } from "../shipping";
import "./crm.css";
import { itemsOf, type LineItem } from "./InquiryLines";
import { OrderContent, OrderStatusTag } from "./OrderContent";
import {
  cleanOrder,
  ORDER_FIELDS,
  orderValues,
  type Order,
  type OrderLineValues,
  type OrderValues,
} from "./orderFields";
import { OrderGoods } from "./OrderGoods";
import { OrderLineFields } from "./OrderLines";
import { readCustomer, useManagers } from "./queries";
import { useOrderSums } from "./useCalculation";
import { useBeginOrder } from "./useBeginOrder";

const params = ({ id, version }: EditedRecord) => ({
  path: { order_id: id },
  header: { "if-match": `"${version}"` },
});
const itemsBy = (items: LineItem[]) => new Map(items.map((item) => [item.id, item]));

/** PG-SAL-02: a customer order (FR-SAL-01, 09, 16). */
export function OrderEditor(props: { order: Order }) {
  const t = useT();
  const { api, can, path } = useCompany();
  const managers = useManagers();
  const units = useUnits();
  const [chosenItems, setItems] = useState<LineItem[]>([]);
  const { dialog, open, close } = useDialog<"confirm" | "cancel" | "boms" | "close">();
  const begin = useBeginOrder();
  const editor = useRecordEditor<Order, OrderValues>({
    record: props.order,
    initial: () => orderValues(props.order),
    valuesOf: orderValues,
    clean: cleanOrder,
    // whoever does not see the prices cannot change the order either
    locked: ({ status }) =>
      ["shipped", "closed", "canceled"].includes(status) || !can("prices:read"),
    list: "customer-orders",
    dependents: ["stock"],
    saved: t("order.saved"),
    requests: {
      read: (id) =>
        call(api.GET("/api/v1/customer-orders/{order_id}", { params: { path: { order_id: id } } })),
      create: () => Promise.reject(new Error("an order begins on another page")),
      change: (order, body) =>
        call(api.PATCH("/api/v1/customer-orders/{order_id}", { params: params(order), body })),
      remove: (order) =>
        call(api.DELETE("/api/v1/customer-orders/{order_id}", { params: params(order) })),
      restore: (order) =>
        call(api.POST("/api/v1/customer-orders/{order_id}/restore", { params: params(order) })),
    },
  });
  const { form, changed, editable } = editor;
  const base = editor.base!;
  const { status, lines } = base;
  const isConfirmed = !["draft", "canceled"].includes(status);
  const isShipped = ["shipped", "closed"].includes(status);
  const mayRemove = can("customer_orders:delete") && can("prices:read");

  const move = async (action: "confirm" | "reopen" | "cancel" | "current-boms") => {
    await editor.orConflict({}, async () =>
      editor.show(
        await call(
          api.POST(`/api/v1/customer-orders/{order_id}/${action}`, { params: params(base) }),
        ),
      ),
    );
    close(); // also after a conflict, which has a dialog of its own
  };
  const reopen = useSubmit(() => move("reopen"));
  /** The end of the order, or not after all (FR-FBK-04). */
  const end = async (action: "close" | "open-again") => {
    await editor.orConflict({}, async () => {
      await call(
        api.POST(`/api/v1/customer-orders/{order_id}/${action}`, { params: params(base) }),
      );
      const path = { order_id: base.id };
      editor.show(await call(api.GET("/api/v1/customer-orders/{order_id}", { params: { path } })));
    });
    close();
  };
  const openAgain = useSubmit(() => end("open-again"));
  const copy = useSubmit(() => begin({ copy_of_id: base.id }));

  const known = itemsBy([...chosenItems, ...itemsOf(lines)]);
  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });

  const words = (field: string, value: unknown, theirs: Order) => {
    if (value == null || value === "") return "–";
    if (field === "lines")
      return (
        <Lines
          lines={value as OrderLineValues[]}
          known={itemsBy([...known.values(), ...itemsOf(theirs.lines)])}
          units={units.data ?? []}
        />
      );
    if (field === "language") return t(`customer.language.${value as Order["language"]}`);
    if (field === "payment_from") return t(`vendor.paymentFrom.${value as string}` as TextKey);
    if (field === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    return String(value);
  };
  const withoutItem = lines.filter((line) => !line.item_id).map((line) => line.description);
  const oldBoms = lines.some((line) => !line.bom_is_current);
  const saveFirst = { disabled: changed, title: changed ? t("quotation.saveFirst") : undefined };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="order"
        nameOf={({ customer_name }) => customer_name}
        mayDelete={mayRemove && status === "draft"}
        tag={<OrderStatusTag status={status} is_overdue={base.is_overdue} />}
        actions={
          <>
            {can("prices:read") && (
              <PdfButton
                unsaved={changed}
                request={() =>
                  api.GET("/api/v1/customer-orders/{order_id}/document", {
                    params: { path: { order_id: base.id } },
                    parseAs: "blob",
                  })
                }
              />
            )}
            {can("customer_orders:create") && can("prices:read") && (
              <Button loading={copy.pending} {...saveFirst} onClick={() => void copy.run()}>
                {t("order.copy")}
              </Button>
            )}
            {editable && status === "draft" && (
              <Button type="primary" {...saveFirst} onClick={() => open("confirm")}>
                {t("order.confirm")}
              </Button>
            )}
            {editable && isConfirmed && (
              <>
                {oldBoms && (
                  <Button {...saveFirst} onClick={() => open("boms")}>
                    {t("order.useCurrentBoms")}
                  </Button>
                )}
                <Button loading={reopen.pending} {...saveFirst} onClick={() => void reopen.run()}>
                  {t("order.reopen")}
                </Button>
              </>
            )}
            {status === "shipped" && can("customer_orders:update") && (
              <Button type="primary" onClick={() => open("close")}>
                {t("order.close")}
              </Button>
            )}
            {status === "closed" && can("customer_orders:update") && (
              <Button loading={openAgain.pending} onClick={() => void openAgain.run()}>
                {t("order.openAgain")}
              </Button>
            )}
            {mayRemove && isConfirmed && !isShipped && (
              <Button danger {...saveFirst} onClick={() => open("cancel")}>
                {t("order.cancel")}
              </Button>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(ORDER_FIELDS[name as keyof OrderValues]),
          text: words(name, value, theirs),
        })}
      >
        <ErrorAlert error={reopen.error ?? copy.error ?? openAgain.error} />
        <Space size={[24, 4]} wrap className="quotation-links">
          <span>
            {t("customer")}:{" "}
            {can("customers:read") ? (
              <Link to={path(`/customers/${base.customer_id}`)}>
                {base.customer_code} {base.customer_name}
              </Link>
            ) : (
              `${base.customer_code} ${base.customer_name}`
            )}
          </span>
          {base.quotation_id && (
            <span>
              {t("quotation")}:{" "}
              {can("quotations:read") ? (
                <Link to={path(`/quotations/${base.quotation_id}`)}>{base.quotation_code}</Link>
              ) : (
                base.quotation_code
              )}{" "}
              ({t("quotation.version", { n: base.quotation_number ?? "" })})
            </span>
          )}
          <ReplacementFor orderId={base.id} />
        </Space>
        {editable ? (
          <Fields
            order={base}
            people={people}
            known={known}
            onItem={(item) => setItems((before) => [...before, item])}
            form={form}
          />
        ) : (
          <OrderContent order={base} />
        )}
      </RecordPage>
      {isConfirmed && <OrderGoods order={base} onChanged={(order) => editor.refreshed(order)} />}
      {isConfirmed && <ShipmentsOfOrder order={base} unsaved={changed} />}
      {isConfirmed && <FeedbackOfOrder order={base} unsaved={changed} />}
      {isShipped && <Comparison orderId={base.id} />}
      {dialog === "confirm" && (
        <ConfirmDialog
          title={t("order.confirm.title", { name: base.code })}
          action={t("order.confirm")}
          onConfirm={() => move("confirm")}
          onClose={close}
        >
          {t("order.confirm.text")}
          {withoutItem.length > 0 && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: 16 }}
              message={t("order.confirm.withoutItem", { names: withoutItem.join(", ") })}
            />
          )}
        </ConfirmDialog>
      )}
      {dialog === "cancel" && (
        <ConfirmDialog
          title={t("order.cancel.title", { name: base.code })}
          action={t("order.cancel")}
          danger
          onConfirm={() => move("cancel")}
          onClose={close}
        >
          {t("order.cancel.text")}
        </ConfirmDialog>
      )}
      {dialog === "close" && (
        <ConfirmDialog
          title={t("order.close.title", { name: base.code })}
          action={t("order.close")}
          onConfirm={() => end("close")}
          onClose={close}
        >
          {t("order.close.text")}
        </ConfirmDialog>
      )}
      {dialog === "boms" && (
        <ConfirmDialog
          title={t("order.useCurrentBoms")}
          action={t("order.useCurrentBoms")}
          onConfirm={() => move("current-boms")}
          onClose={close}
        >
          {t("order.useCurrentBoms.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

function Fields(props: {
  order: Order;
  people: { value: string; label: string }[];
  known: Map<string, LineItem>;
  onItem: (item: LineItem) => void;
  form: ReturnType<typeof useRecordEditor<Order, OrderValues>>["form"];
}) {
  const { order, people, known, onItem, form } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const typed = (Form.useWatch([], form) as Partial<OrderValues> | undefined) ?? orderValues(order);
  const { result, error } = useOrderSums(typed);
  const currency = typed.currency ?? order.currency;
  const customer = useQuery({
    queryKey: key("customers", "people", order.customer_id),
    queryFn: () => readCustomer(api, order.customer_id),
    enabled: can("customers:read"),
  });
  const past = Boolean(typed.deliver_on) && typed.deliver_on! < dayFromToday();
  return (
    <>
      <div className="record-form__columns">
        <div>
          <Form.Item name="customer_reference" label={t("order.reference")}>
            <Input autoComplete="off" maxLength={100} />
          </Form.Item>
          <Form.Item
            name="deliver_on"
            label={t("order.deliverOn")}
            extra={past ? t("order.deliverOn.past") : undefined}
          >
            <Input type="date" min="2000-01-01" max="2999-12-31" />
          </Form.Item>
          <Form.Item name="shipping_address" label={t("order.shippingAddress")}>
            <Input.TextArea autoSize={{ minRows: 3, maxRows: 8 }} maxLength={1000} />
          </Form.Item>
          <Form.Item name="delivery_terms" label={t("order.deliveryTerms")}>
            <Input autoComplete="off" maxLength={200} />
          </Form.Item>
          <Form.Item name="contact_name" label={t("inquiry.contact")}>
            <AutoComplete
              options={(customer.data?.contacts ?? []).map(({ name }) => ({ value: name }))}
              filterOption={(text, option) =>
                Boolean(option?.value.toLowerCase().includes(text.toLowerCase()))
              }
              maxLength={100}
            />
          </Form.Item>
        </div>
        <div>
          <CurrencyField />
          <PercentField name="discount" label={t("quotation.discount")} />
          <PercentField name="tax_rate" label={t("quotation.taxRate")} />
          <PaymentFields days={typed.payment_days ?? ""} />
          <Form.Item name="language" label={t("customer.language")}>
            <Select
              options={(["th", "en"] as const).map((value) => ({
                value,
                label: t(`customer.language.${value}`),
              }))}
            />
          </Form.Item>
          <Form.Item name="manager_id" label={t("customer.manager")}>
            <Select allowClear showSearch optionFilterProp="label" options={people} />
          </Form.Item>
          <Form.Item
            name="code"
            label={t("vendor.code")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={60} />
          </Form.Item>
        </div>
      </div>
      <OrderLineFields
        currency={currency}
        amounts={result?.amounts}
        known={known}
        saved={order.lines}
        onItem={onItem}
      />
      <ErrorAlert error={error} />
      <DocumentTotals
        totals={result?.totals}
        currency={currency}
        discount={typed.discount}
        taxRate={typed.tax_rate}
        without={t("order.noTotal")}
      />
      <Form.Item name="notes" label={t("quotation.notes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
      <Form.Item name="internal_notes" label={t("order.internalNotes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
    </>
  );
}

/** To read, for when somebody else has saved the order meanwhile. */
function Lines(props: {
  lines: OrderLineValues[];
  known: Map<string, LineItem>;
  units: { id: string; name: string }[];
}) {
  const decimal = useDecimal();
  return (
    <ol className="inquiry-lines">
      {props.lines.map((line, index) => {
        const code = props.known.get(line.item_id ?? "")?.code;
        const unit = props.units.find(({ id }) => id === line.unit_id)?.name;
        return (
          <li key={index}>
            {line.description}
            {code && ` (${code})`}: {decimal(line.quantity)} {unit} ×{" "}
            {line.price ? decimal(line.price, 2) : "?"}
            {Number(line.discount) ? ` −${line.discount} %` : ""}
            {line.deliver_on && `, ${line.deliver_on}`}
          </li>
        );
      })}
    </ol>
  );
}
