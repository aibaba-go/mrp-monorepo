import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  ErrorAlert,
  FormDialog,
  QueryView,
  useDecimal,
  useDialog,
  useMoment,
  useSubmit,
} from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  AutoComplete,
  Button,
  Form,
  Input,
  Modal,
  Radio,
  Select,
  Space,
  Typography,
} from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { DocumentTotals } from "../../components/DocumentTotals";
import { PdfButton } from "../../components/PdfButton";
import { PercentField } from "../../components/fields";
import { CurrencyField, PaymentFields } from "../../components/party";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import "./crm.css";
import { itemsOf, type LineItem } from "./InquiryLines";
import { OrdersOf } from "./OrderPages";
import { readCustomer, useManagers } from "./queries";
import { QuotationContent, QuotationStatusTag } from "./QuotationContent";
import {
  cleanQuotation,
  QUOTATION_FIELDS,
  QUOTATION_STATUSES,
  quotationValues,
  type OfferValues,
  type Quotation,
  type QuotationValues,
} from "./quotationFields";
import { QuotationLineFields } from "./QuotationLines";
import { useCalculation } from "./useCalculation";

type Dialog = { kind: "send" | "accept" | "reject" | "discard" } | { kind: "read"; number: number };

const params = ({ id, version }: EditedRecord) => ({
  path: { quotation_id: id },
  header: { "if-match": `"${version}"` },
});
const itemsBy = (items: LineItem[]) => new Map(items.map((item) => [item.id, item]));

/** PG-INQ-04: the current version of a quotation, to change while it is a draft (FR-INQ-08 to 14). */
export function QuotationEditor(props: { quotation: Quotation }) {
  const t = useT();
  const { api, can, path } = useCompany();
  const managers = useManagers();
  const units = useUnits();
  const moment = useMoment();
  const [chosenItems, setItems] = useState<LineItem[]>([]);
  const { dialog, open, close } = useDialog<Dialog>();
  const editor = useRecordEditor<Quotation, QuotationValues>({
    record: props.quotation,
    initial: () => quotationValues(props.quotation),
    valuesOf: quotationValues,
    clean: cleanQuotation,
    locked: ({ status }) => status !== "draft",
    list: "quotations",
    dependents: ["inquiries"],
    saved: t("quotation.saved"),
    requests: {
      read: (id) =>
        call(
          api.GET("/api/v1/quotations/{quotation_id}", { params: { path: { quotation_id: id } } }),
        ),
      create: () => Promise.reject(new Error("a quotation begins on another page")),
      change: (quotation, body) =>
        call(api.PATCH("/api/v1/quotations/{quotation_id}", { params: params(quotation), body })),
      remove: (quotation) =>
        call(api.DELETE("/api/v1/quotations/{quotation_id}", { params: params(quotation) })),
      restore: (quotation) =>
        call(api.POST("/api/v1/quotations/{quotation_id}/restore", { params: params(quotation) })),
    },
  });
  const { form, changed, editable } = editor;
  const base = editor.base!;
  const mayChange = can("quotations:update") && !base.deleted;

  /** Another state of the quotation; a conflict shows as for any other change. */
  const move = async (change: () => Promise<Quotation>) => {
    await editor.orConflict({}, async () => editor.show(await change()));
    close(); // also after a conflict, which has a dialog of its own
  };
  const again = useSubmit((action: "versions" | "reopen") =>
    move(() =>
      call(api.POST(`/api/v1/quotations/{quotation_id}/${action}`, { params: params(base) })),
    ),
  );

  const known = itemsBy([...chosenItems, ...itemsOf(base.lines)]);
  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });

  const words = (field: string, value: unknown, theirs: Quotation) => {
    if (value == null || value === "") return "–";
    if (field === "lines")
      return (
        <Offers
          lines={value as OfferValues[]}
          known={itemsBy([...known.values(), ...itemsOf(theirs.lines)])}
          units={units.data ?? []}
        />
      );
    if (field === "language") return t(`customer.language.${value as Quotation["language"]}`);
    if (field === "payment_from") return t(`vendor.paymentFrom.${value as string}` as TextKey);
    if (field === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    return String(value);
  };
  const { status } = base;
  return (
    <>
      <RecordPage
        editor={editor}
        texts="quotation"
        nameOf={({ title }) => title}
        tag={
          <Space size={4}>
            <span>{t("quotation.version", { n: base.number })}</span>
            <QuotationStatusTag status={status} is_expired={base.is_expired} />
          </Space>
        }
        actions={
          <>
            <QuotationPdf quotation={base} number={base.number} unsaved={changed} />
            {mayChange && (
              <>
                {status === "draft" && base.versions.length > 1 && (
                  <Button onClick={() => open({ kind: "discard" })}>
                    {t("quotation.discard")}
                  </Button>
                )}
                {status === "draft" && (
                  <Button
                    type="primary"
                    disabled={changed}
                    title={changed ? t("quotation.saveFirst") : undefined}
                    onClick={() => open({ kind: "send" })}
                  >
                    {t("quotation.send")}
                  </Button>
                )}
                {status === "sent" && (
                  <>
                    <Button type="primary" onClick={() => open({ kind: "accept" })}>
                      {t("quotation.accept")}
                    </Button>
                    <Button onClick={() => open({ kind: "reject" })}>
                      {t("quotation.reject")}
                    </Button>
                  </>
                )}
                {(status === "sent" || status === "rejected") && (
                  <Button loading={again.pending} onClick={() => void again.run("versions")}>
                    {t("quotation.newVersion")}
                  </Button>
                )}
                {(status === "accepted" || status === "rejected") && (
                  <Button loading={again.pending} onClick={() => void again.run("reopen")}>
                    {t("quotation.reopen")}
                  </Button>
                )}
              </>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(QUOTATION_FIELDS[name as keyof QuotationValues]),
          text: words(name, value, theirs),
        })}
      >
        <ErrorAlert error={again.error} />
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
          {base.inquiry_id && (
            <span>
              {t("inquiry")}:{" "}
              {can("inquiries:read") ? (
                <Link to={path(`/inquiries/${base.inquiry_id}`)}>{base.inquiry_code}</Link>
              ) : (
                base.inquiry_code
              )}
            </span>
          )}
        </Space>
        {editable ? (
          <DraftFields
            quotation={base}
            people={people}
            known={known}
            onItem={(item) => setItems((before) => [...before, item])}
            onFilled={editor.noticeChange}
            form={form}
          />
        ) : (
          <QuotationContent content={base} />
        )}
      </RecordPage>
      {can("customer_orders:read") && <OrdersOf key={status} quotation={base} />}
      {base.versions.length > 1 && (
        <section className="interactions" aria-label={t("quotation.versions")}>
          <Typography.Title level={2}>{t("quotation.versions")}</Typography.Title>
          <ul className="quotation-versions">
            {base.versions.map((one) => (
              <li key={one.number}>
                <Button
                  type="link"
                  size="small"
                  disabled={one.number === base.number}
                  onClick={() => open({ kind: "read", number: one.number })}
                >
                  {t("quotation.version", { n: one.number })}
                </Button>
                {t(QUOTATION_STATUSES[one.status])}
                {one.sent_at && ` · ${moment(one.sent_at)}`}
                {one.reject_reason && ` · ${one.reject_reason}`}
              </li>
            ))}
          </ul>
        </section>
      )}
      {dialog?.kind === "send" && (
        <ConfirmDialog
          title={t("quotation.send.title")}
          action={t("quotation.send")}
          onConfirm={() =>
            move(() =>
              call(api.POST("/api/v1/quotations/{quotation_id}/send", { params: params(base) })),
            )
          }
          onClose={close}
        >
          {t("quotation.send.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "discard" && (
        <ConfirmDialog
          title={t("quotation.discard.title", { n: base.number })}
          action={t("quotation.discard")}
          danger
          onConfirm={() =>
            move(() =>
              call(api.DELETE("/api/v1/quotations/{quotation_id}/draft", { params: params(base) })),
            )
          }
          onClose={close}
        >
          {t("quotation.discard.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "accept" && (
        <AcceptDialog
          quotation={base}
          onAccept={(chosen) =>
            move(() =>
              call(
                api.POST("/api/v1/quotations/{quotation_id}/accept", {
                  params: params(base),
                  body: { chosen },
                }),
              ),
            )
          }
          onClose={close}
        />
      )}
      {dialog?.kind === "reject" && (
        <FormDialog<{ reason: string }>
          title={t("quotation.reject")}
          action={t("quotation.reject.save")}
          submit={({ reason }) =>
            move(() =>
              call(
                api.POST("/api/v1/quotations/{quotation_id}/reject", {
                  params: params(base),
                  body: { reason },
                }),
              ),
            )
          }
          onClose={close}
        >
          <Form.Item
            name="reason"
            label={t("quotation.rejectReason")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoComplete="off" maxLength={200} />
          </Form.Item>
        </FormDialog>
      )}
      {dialog?.kind === "read" && (
        <OldVersion quotation={base} number={dialog.number} onClose={close} />
      )}
    </>
  );
}

function DraftFields(props: {
  quotation: Quotation;
  people: { value: string; label: string }[];
  known: Map<string, LineItem>;
  onItem: (item: LineItem) => void;
  onFilled: () => void;
  form: ReturnType<typeof useRecordEditor<Quotation, QuotationValues>>["form"];
}) {
  const { quotation, people, known, onItem, onFilled, form } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const [markup, setMarkup] = useState("");
  const typed =
    (Form.useWatch([], form) as Partial<QuotationValues> | undefined) ?? quotationValues(quotation);
  const { result, current, error } = useCalculation(typed, markup);
  const currency = typed.currency ?? quotation.currency;
  const customer = useQuery({
    queryKey: key("customers", "people", quotation.customer_id),
    queryFn: () => readCustomer(api, quotation.customer_id),
    enabled: can("customers:read"),
  });
  const proposed = result?.lines.some(({ prices }) => prices.some((one) => one.suggested != null));
  const propose = () => {
    const lines = form.getFieldValue("lines") as OfferValues[];
    form.setFieldValue(
      "lines",
      lines.map((line, index) => ({
        ...line,
        prices: line.prices.map((one, n) => ({
          ...one,
          price: result?.lines[index]?.prices[n]?.suggested ?? one.price,
        })),
      })),
    );
    onFilled();
  };
  return (
    <>
      <div className="record-form__columns">
        <div>
          <Form.Item
            name="title"
            label={t("inquiry.title")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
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
          <Form.Item name="valid_until" label={t("quotation.validUntil")}>
            <Input type="date" min="2000-01-01" max="2999-12-31" />
          </Form.Item>
          <Form.Item
            name="delivery"
            label={t("quotation.delivery")}
            extra={t("quotation.delivery.hint")}
          >
            <Input autoComplete="off" maxLength={200} />
          </Form.Item>
          <PaymentFields days={typed.payment_days ?? ""} />
        </div>
        <div>
          <CurrencyField />
          <PercentField name="discount" label={t("quotation.discount")} />
          <PercentField name="tax_rate" label={t("quotation.taxRate")} />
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
      <QuotationLineFields currency={currency} calculation={result} known={known} onItem={onItem} />
      {can("costs:read") && (
        <Space wrap className="quotation-markup">
          <label htmlFor="quotation-markup">{t("quotation.markup")}</label>
          <Input
            id="quotation-markup"
            autoComplete="off"
            inputMode="decimal"
            suffix="%"
            value={markup}
            onChange={(event) => setMarkup(event.target.value)}
          />
          <Button disabled={!proposed || !current} onClick={propose}>
            {t("quotation.propose")}
          </Button>
          {result?.rate_missing && (
            <Alert type="warning" showIcon message={t("quotation.rateMissing", { currency })} />
          )}
        </Space>
      )}
      <ErrorAlert error={error} />
      <DocumentTotals
        totals={result?.totals}
        currency={currency}
        discount={typed.discount}
        taxRate={typed.tax_rate}
        without={t("quotation.noTotal")}
      />
      <Form.Item name="notes" label={t("quotation.notes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
    </>
  );
}

/** Which quantity the customer takes of each line that has several (AC-INQ-24). */
function AcceptDialog(props: {
  quotation: Quotation;
  onAccept: (chosen: string[]) => Promise<unknown>;
  onClose: () => void;
}) {
  const { quotation, onAccept, onClose } = props;
  const t = useT();
  const decimal = useDecimal();
  const several = quotation.lines
    .map((line, index) => ({ line, name: `line${index}` }))
    .filter(({ line }) => line.prices.length > 1);
  return (
    <FormDialog<Record<string, string>>
      title={t("quotation.accept.title")}
      action={t("quotation.accept")}
      submit={(values) => onAccept(several.map(({ name }) => values[name]!))}
      onClose={onClose}
    >
      <Typography.Paragraph>{t("quotation.accept.text")}</Typography.Paragraph>
      {several.map(({ line, name }) => (
        <Form.Item
          key={name}
          name={name}
          label={line.description.split("\n")[0]}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("quotation.accept.choose") }]}
        >
          <Radio.Group
            className="quotation-choices"
            options={line.prices.map((one) => ({
              value: one.id,
              label: `${decimal(one.quantity)} ${line.unit_name} × ${decimal(one.price ?? "0", 2)} ${
                quotation.currency
              }`,
            }))}
          />
        </Form.Item>
      ))}
    </FormDialog>
  );
}

function OldVersion(props: { quotation: Quotation; number: number; onClose: () => void }) {
  const { quotation, number, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("quotations", "version", quotation.id, String(number)),
    queryFn: () =>
      call(
        api.GET("/api/v1/quotations/{quotation_id}/versions/{number}", {
          params: { path: { quotation_id: quotation.id, number } },
        }),
      ),
  });
  return (
    <Modal
      open
      width={1000}
      title={`${quotation.code} ${t("quotation.version", { n: number })}`}
      onCancel={onClose}
      footer={
        <Space>
          <QuotationPdf quotation={quotation} number={number} />
          <Button onClick={onClose}>{t("close")}</Button>
        </Space>
      }
    >
      <QueryView query={query}>{(content) => <QuotationContent content={content} />}</QueryView>
    </Modal>
  );
}

/** To read, for when somebody else has saved the draft meanwhile. */
function Offers(props: {
  lines: OfferValues[];
  known: Map<string, LineItem>;
  units: { id: string; name: string }[];
}) {
  const decimal = useDecimal();
  return (
    <ol className="inquiry-lines">
      {props.lines.map((line, index) => {
        const code = props.known.get(line.item_id ?? "")?.code;
        const unit = props.units.find(({ id }) => id === line.unit_id)?.name;
        const prices = line.prices.map(
          ({ quantity, price }) => `${decimal(quantity)} × ${price ? decimal(price, 2) : "?"}`,
        );
        return (
          <li key={index}>
            {line.description}
            {code && ` (${code})`}: {prices.join(" / ")} {unit}
            {Number(line.discount) ? ` −${line.discount} %` : ""}
          </li>
        );
      })}
    </ol>
  );
}

/** The paper of a version (FR-DOC-01). */
function QuotationPdf(props: { quotation: { id: string }; number: number; unsaved?: boolean }) {
  const { quotation, number, unsaved } = props;
  const { api } = useCompany();
  const path = { quotation_id: quotation.id, number };
  return (
    <PdfButton
      unsaved={unsaved}
      request={() =>
        api.GET("/api/v1/quotations/{quotation_id}/versions/{number}/document", {
          params: { path },
          parseAs: "blob",
        })
      }
    />
  );
}
