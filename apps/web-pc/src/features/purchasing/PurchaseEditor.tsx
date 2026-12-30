import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  DecimalField,
  ErrorAlert,
  StatusTag,
  useDecimal,
  useDialog,
  useSubmit,
} from "@mrp/ui";
import { Button, Descriptions, Form, Input, Select, Space } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { DocumentTotals } from "../../components/DocumentTotals";
import { PercentField } from "../../components/fields";
import { CurrencyField } from "../../components/party";
import { isDecimal, isPercent, plainNumber } from "../../components/quantities";
import { PdfButton } from "../../components/PdfButton";
import { RecordPage } from "../../components/RecordPage";
import { useAnswer } from "../../components/useAnswer";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import {
  cleanPurchase,
  PURCHASE_FIELDS,
  PURCHASE_STATUSES,
  purchaseValues,
  type Purchase,
  type PurchaseInList,
  type PurchaseLine,
  type PurchaseLineValues,
  type PurchaseValues,
} from "./orderFields";
import { PurchaseGoods, ReceiveDialog } from "./PurchaseGoods";
import { PurchaseLineFields, type PurchaseItem } from "./PurchaseLines";
import "./purchases.css";
import { usePurchaseManagers } from "./usePurchaseManagers";

const params = ({ id, version }: EditedRecord) => ({
  path: { order_id: id },
  header: { "if-match": `"${version}"` },
});
const itemsOf = (lines: PurchaseLine[]): PurchaseItem[] =>
  lines.flatMap(({ item_id, item_code, item_name, unit_id }) =>
    item_id ? [{ id: item_id, code: item_code!, name: item_name!, unit_id }] : [],
  );
const TONES = {
  new: "neutral",
  ordered: "warning",
  received: "success",
  canceled: "neutral",
} as const;

export function PurchaseStatusTag(props: Pick<PurchaseInList, "status" | "is_overdue">) {
  const t = useT();
  return (
    <>
      <StatusTag tone={TONES[props.status]}>{t(PURCHASE_STATUSES[props.status])}</StatusTag>
      {props.is_overdue && (
        <>
          {" "}
          <StatusTag tone="warning">{t("order.overdue")}</StatusTag>
        </>
      )}
    </>
  );
}

type Dialog =
  { kind: "order" | "receive" | "cancel" } | { kind: "undo" | "close"; line: PurchaseLine };

/** PG-PUR-02: a purchase order (FR-PUR-02 to 07, 13). */
export function PurchaseEditor(props: { order: Purchase }) {
  const t = useT();
  const { api, can, path } = useCompany();
  const units = useUnits();
  const managers = usePurchaseManagers();
  const [chosenItems, setItems] = useState<PurchaseItem[]>([]);
  const { dialog, open, close } = useDialog<Dialog>();
  const costs = can("costs:read");
  const editor = useRecordEditor<Purchase, PurchaseValues>({
    record: props.order,
    initial: () => purchaseValues(props.order),
    valuesOf: purchaseValues,
    clean: cleanPurchase,
    // whoever does not see the prices cannot change the order either
    locked: ({ status }) => status === "received" || status === "canceled" || !costs,
    list: "purchase-orders",
    dependents: ["stock", "customer-orders"],
    saved: t("purchase.saved"),
    requests: {
      read: (id) =>
        call(api.GET("/api/v1/purchase-orders/{order_id}", { params: { path: { order_id: id } } })),
      create: () => Promise.reject(new Error("a purchase order begins on another page")),
      change: (order, body) =>
        call(api.PATCH("/api/v1/purchase-orders/{order_id}", { params: params(order), body })),
      remove: (order) =>
        call(api.DELETE("/api/v1/purchase-orders/{order_id}", { params: params(order) })),
      restore: (order) =>
        call(api.POST("/api/v1/purchase-orders/{order_id}/restore", { params: params(order) })),
    },
  });
  const { form, changed, editable } = editor;
  const base = editor.base!;
  const { status, lines } = base;
  const mayRemove = can("purchase_orders:delete") && costs;
  const received = lines.some((line) => line.received_at != null);

  const move = async (change: () => Promise<Purchase>) => {
    await editor.orConflict({}, async () => editor.show(await change()));
    close(); // also after a conflict, which has a dialog of its own
  };
  const act = (action: "order" | "reopen" | "cancel") =>
    move(() =>
      call(api.POST(`/api/v1/purchase-orders/{order_id}/${action}`, { params: params(base) })),
    );
  const actOnLine = (line: PurchaseLine, action: "undo-receipt" | "close") => {
    const { path: address, header } = params(base);
    const of = { path: { ...address, line_id: line.id }, header };
    return move(() =>
      call(
        api.POST(`/api/v1/purchase-orders/{order_id}/lines/{line_id}/${action}`, { params: of }),
      ),
    );
  };
  const receive = (body: components["schemas"]["Receipt"]) =>
    move(() =>
      call(api.POST("/api/v1/purchase-orders/{order_id}/receive", { params: params(base), body })),
    );
  const reopen = useSubmit(() => act("reopen"));

  const known = new Map([...chosenItems, ...itemsOf(lines)].map((item) => [item.id, item]));
  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });
  const words = (field: string, value: unknown, theirs: Purchase) => {
    if (value == null || value === "") return "–";
    if (field === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    if (field !== "lines") return String(value);
    const names = new Map([...known.values(), ...itemsOf(theirs.lines)].map((i) => [i.id, i.code]));
    return (
      <Lines
        lines={value as PurchaseLineValues[]}
        codes={names}
        units={new Map((units.data ?? []).map(({ id, name }) => [id, name]))}
      />
    );
  };
  const saveFirst = { disabled: changed, title: changed ? t("quotation.saveFirst") : undefined };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="purchase"
        nameOf={({ vendor_name }) => vendor_name}
        mayDelete={mayRemove && (base.deleted || status === "new")}
        tag={<PurchaseStatusTag status={status} is_overdue={base.is_overdue} />}
        actions={
          <>
            {costs && (
              <PdfButton
                languages
                unsaved={changed}
                request={(language) =>
                  api.GET("/api/v1/purchase-orders/{order_id}/document", {
                    params: { path: { order_id: base.id }, query: { language } },
                    parseAs: "blob",
                  })
                }
              />
            )}
            {editable && status === "new" && (
              <Button type="primary" {...saveFirst} onClick={() => open({ kind: "order" })}>
                {t("purchase.order")}
              </Button>
            )}
            {editable && status === "ordered" && !received && (
              <Button loading={reopen.pending} {...saveFirst} onClick={() => void reopen.run()}>
                {t("purchase.reopen")}
              </Button>
            )}
            {mayRemove && status === "ordered" && !received && (
              <Button danger {...saveFirst} onClick={() => open({ kind: "cancel" })}>
                {t("order.cancel")}
              </Button>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(PURCHASE_FIELDS[name as keyof PurchaseValues]),
          text: words(name, value, theirs),
        })}
      >
        <ErrorAlert error={reopen.error} />
        <Space size={[24, 4]} wrap className="purchase-links">
          <span>
            {t("vendor")}:{" "}
            {can("vendors:read") ? (
              <Link to={path(`/vendors/${base.vendor_id}`)}>
                {base.vendor_code} {base.vendor_name}
              </Link>
            ) : (
              `${base.vendor_code} ${base.vendor_name}`
            )}
          </span>
          {base.ordered_on && <span>{t("purchase.orderedOn", { day: base.ordered_on })}</span>}
          {!editable && base.manager_name && (
            <span>
              {t("customer.manager")}: {base.manager_name}
            </span>
          )}
        </Space>
        {editable ? (
          <Fields
            order={base}
            received={received}
            people={people}
            known={known}
            onItem={(item) => setItems((before) => [...before, item])}
            form={form}
          />
        ) : (
          <ReadOnly order={base} />
        )}
      </RecordPage>
      {(status === "ordered" || status === "received") && (
        <PurchaseGoods
          order={base}
          mayClose={editable}
          unsaved={changed}
          busy={reopen.pending}
          onReceive={() => open({ kind: "receive" })}
          onUndo={(line) => open({ kind: "undo", line })}
          onClose={(line) => open({ kind: "close", line })}
        />
      )}
      {dialog?.kind === "order" && (
        <ConfirmDialog
          title={t("purchase.order.title", { name: base.code })}
          action={t("purchase.order")}
          onConfirm={() => act("order")}
          onClose={close}
        >
          {t("purchase.order.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "cancel" && (
        <ConfirmDialog
          title={t("order.cancel.title", { name: base.code })}
          action={t("order.cancel")}
          danger
          onConfirm={() => act("cancel")}
          onClose={close}
        >
          {t("order.cancel.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "receive" && (
        <ReceiveDialog order={base} onReceive={receive} onClose={close} />
      )}
      {dialog?.kind === "undo" && (
        <ConfirmDialog
          title={t("purchase.undo.title", { name: dialog.line.description })}
          action={t("purchase.undo")}
          danger
          onConfirm={() => actOnLine(dialog.line, "undo-receipt")}
          onClose={close}
        >
          {t("purchase.undo.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "close" && (
        <ConfirmDialog
          title={t("purchase.close.title", { name: dialog.line.description })}
          action={t("purchase.close")}
          danger
          onConfirm={() => actOnLine(dialog.line, "close")}
          onClose={close}
        >
          {t("purchase.close.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

/** What the server is asked for the sums; nothing while something is no number. */
function questionOf(typed: Partial<PurchaseValues>) {
  const { currency, lines } = typed;
  if (!currency || !lines?.length) return undefined;
  const number = (text?: string) => plainNumber(text ?? "") || "0";
  const question = {
    ...{ currency, discount: number(typed.discount), tax_rate: number(typed.tax_rate) },
    fees: number(typed.fees),
    lines: lines.map((line) => ({
      quantity: plainNumber(line?.quantity ?? ""),
      price: isDecimal(line?.price) ? plainNumber(line.price) : null,
    })),
  };
  const fine =
    isPercent(question.discount) &&
    isPercent(question.tax_rate) &&
    /^[0-9]{1,14}(\.[0-9]{1,2})?$/.test(question.fees) &&
    question.lines.every(({ quantity }) => isDecimal(quantity) && Number(quantity) > 0);
  return fine ? question : undefined;
}

function Fields(props: {
  order: Purchase;
  received: boolean;
  people: { value: string; label: string }[];
  known: Map<string, PurchaseItem>;
  onItem: (item: PurchaseItem) => void;
  form: ReturnType<typeof useRecordEditor<Purchase, PurchaseValues>>["form"];
}) {
  const { order, received, people, known, onItem, form } = props;
  const t = useT();
  const { api } = useCompany();
  const typed =
    (Form.useWatch([], form) as Partial<PurchaseValues> | undefined) ?? purchaseValues(order);
  const { data, error } = useAnswer("purchase-orders", questionOf(typed), (body) =>
    call(api.POST("/api/v1/purchase-orders/calculate", { body })),
  );
  const sums = data?.amounts.length === typed.lines?.length ? data : undefined;
  const currency = typed.currency ?? order.currency;
  return (
    <>
      <div className="record-form__columns">
        <div>
          <Form.Item name="expected_on" label={t("purchase.expectedOn")}>
            <Input type="date" min="2000-01-01" max="2999-12-31" />
          </Form.Item>
          <Form.Item name="vendor_reference" label={t("purchase.reference")}>
            <Input autoComplete="off" maxLength={100} />
          </Form.Item>
          <Form.Item
            name="code"
            label={t("vendor.code")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={60} />
          </Form.Item>
          <PercentField name="tax_rate" label={t("quotation.taxRate")} />
          <Form.Item name="manager_id" label={t("customer.manager")}>
            <Select allowClear showSearch optionFilterProp="label" options={people} />
          </Form.Item>
        </div>
        {/* what is in stock already has its costs from these */}
        <fieldset disabled={received} className="purchase-costs">
          <CurrencyField />
          <DecimalField
            name="exchange_rate"
            label={t("purchase.rate")}
            unit={`THB / ${currency}`}
            decimals={6}
          />
          <PercentField name="discount" label={t("quotation.discount")} />
          <DecimalField
            name="fees"
            label={t("purchase.fees")}
            extra={t("purchase.fees.hint")}
            unit={currency}
            decimals={2}
          />
        </fieldset>
      </div>
      <PurchaseLineFields
        vendorId={order.vendor_id}
        currency={currency}
        amounts={sums?.amounts}
        known={known}
        saved={order.lines}
        onItem={onItem}
      />
      <ErrorAlert error={error} />
      <DocumentTotals
        totals={sums?.totals}
        currency={currency}
        discount={typed.discount}
        taxRate={typed.tax_rate}
        without={t("order.noTotal")}
      />
      <Form.Item name="notes" label={t("purchase.notes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
      <Form.Item name="internal_notes" label={t("order.internalNotes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
    </>
  );
}

function ReadOnly({ order }: { order: Purchase }) {
  const t = useT();
  const decimal = useDecimal();
  const { can } = useCompany();
  const costs = can("costs:read");
  const facts: [string, string | null | undefined][] = [
    [t("purchase.expectedOn"), order.expected_on],
    [t("purchase.reference"), order.vendor_reference],
    ...(costs && order.exchange_rate != null
      ? [[t("purchase.rate"), `${decimal(order.exchange_rate)} THB / ${order.currency}`] as const]
      : []),
    [t("purchase.notes"), order.notes],
    [t("order.internalNotes"), order.internal_notes],
  ].map(([label, value]) => [label as string, value]);
  return (
    <>
      <Descriptions
        column={{ xs: 1, md: 2 }}
        items={facts.map(([label, value]) => ({
          key: label,
          label,
          children: <span className="purchase-text">{value ?? "–"}</span>,
        }))}
      />
      {costs ? (
        <>
          <ol className="purchase-text">
            {order.lines.map((line) => (
              <li key={line.id}>
                {line.description}: {decimal(line.quantity)} {line.vendor_unit ?? line.unit_name}
                {line.price != null && ` × ${decimal(line.price, 2)}`}
                {line.amount != null && ` = ${decimal(line.amount, 2)} ${order.currency}`}
              </li>
            ))}
          </ol>
          <DocumentTotals
            totals={order.totals}
            currency={order.currency}
            discount={order.discount}
            taxRate={order.tax_rate}
            without={t("order.noTotal")}
          />
        </>
      ) : (
        <p>{t("order.pricesHidden")}</p>
      )}
    </>
  );
}

/** To read, for when somebody else has saved the order meanwhile. */
function Lines(props: {
  lines: PurchaseLineValues[];
  codes: Map<string, string>;
  units: Map<string, string>;
}) {
  const decimal = useDecimal();
  return (
    <ol className="purchase-text">
      {props.lines.map((line, index) => (
        <li key={index}>
          {line.description}
          {line.item_id && ` (${props.codes.get(line.item_id) ?? "?"})`}: {decimal(line.quantity)}{" "}
          {line.vendor_unit || props.units.get(line.unit_id ?? "")} ×{" "}
          {line.price ? decimal(line.price, 2) : "?"}
          {line.expected_on && `, ${line.expected_on}`}
        </li>
      ))}
    </ol>
  );
}
