import { call, type components } from "@mrp/api-client";
import { dayFromToday, useDecimal } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { AutoComplete, Form, Input, Select } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { RecordField } from "../../components/fields";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import "./crm.css";
import {
  cleanInquiry,
  emptyInquiry,
  INQUIRY_FIELDS,
  INQUIRY_STATUSES,
  inquiryValues,
  type Inquiry,
  type InquiryValues,
} from "./inquiryFields";
import { InquiryLineFields, itemsOf, type LineItem } from "./InquiryLines";
import { readCustomer, useFindCustomers, useManagers } from "./queries";
import { QuotationsOf } from "./QuotationPages";

type Schemas = components["schemas"];
interface ShownCustomer {
  id: string;
  code: string;
  name: string;
}

const params = ({ id, version }: EditedRecord) => ({
  path: { inquiry_id: id },
  header: { "if-match": `"${version}"` },
});

/** PG-INQ-02: an inquiry, or a new one, which may begin with a customer (FR-INQ-01 to 04). */
export function InquiryEditor(props: {
  inquiry?: Inquiry;
  customer?: ShownCustomer;
  /** Of the first line of a new one. */
  unitId?: string;
}) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const managers = useManagers();
  const units = useUnits();
  const findCustomers = useFindCustomers();
  const [chosen, setChosen] = useState<ShownCustomer | undefined>(props.customer);
  const [chosenItems, setItems] = useState<LineItem[]>([]);
  const editor = useRecordEditor<Inquiry, InquiryValues>({
    record: props.inquiry,
    initial: () => ({
      ...emptyInquiry(dayFromToday(), props.unitId),
      customer_id: props.customer?.id,
    }),
    valuesOf: inquiryValues,
    clean: cleanInquiry,
    list: "inquiries",
    saved: t("inquiry.saved"),
    requests: {
      read: (id) =>
        call(api.GET("/api/v1/inquiries/{inquiry_id}", { params: { path: { inquiry_id: id } } })),
      create: (values, submissionKey) => {
        // without a choice the server takes the person who is signed in
        const filled = Object.entries(cleanInquiry(values)).filter(([, value]) => value != null);
        const body = Object.fromEntries(filled) as unknown as Schemas["NewInquiry"];
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/inquiries", { params: { header }, body }));
      },
      change: (inquiry, body) =>
        call(api.PATCH("/api/v1/inquiries/{inquiry_id}", { params: params(inquiry), body })),
      remove: (inquiry) =>
        call(api.DELETE("/api/v1/inquiries/{inquiry_id}", { params: params(inquiry) })),
      restore: (inquiry) =>
        call(api.POST("/api/v1/inquiries/{inquiry_id}/restore", { params: params(inquiry) })),
    },
  });
  const { base, initial, form, editable } = editor;
  const lost = (Form.useWatch("status", form) ?? initial.status) === "lost";
  const customerId = base?.customer_id ?? chosen?.id;
  const customer = useQuery({
    queryKey: key("customers", "people", customerId ?? ""),
    queryFn: () => readCustomer(api, customerId!),
    enabled: Boolean(customerId) && can("customers:read"),
  });
  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base?.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base?.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });

  // the saved ones last: they say whether one is still a draft
  const known = itemsBy([...chosenItems, ...itemsOf(base?.lines ?? [])]);
  const words = (field: string, value: unknown, theirs: Inquiry) => {
    if (value == null || value === "") return "–";
    if (field === "lines")
      return (
        <Lines
          lines={value as Wanted[]}
          known={itemsBy([...known.values(), ...itemsOf(theirs.lines)])}
          units={units.data ?? []}
        />
      );
    if (field === "status") return t(INQUIRY_STATUSES[value as Inquiry["status"]]);
    if (field === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    return String(value);
  };
  const day = (name: "received_on" | "wanted_on", required = false) => (
    <Form.Item
      name={name}
      label={t(INQUIRY_FIELDS[name])}
      validateTrigger="onSubmit"
      rules={required ? [{ required, message: t("required") }] : undefined}
    >
      <Input type="date" min="1900-01-01" max="2999-12-31" />
    </Form.Item>
  );
  return (
    <>
      <RecordPage
        editor={editor}
        texts="inquiry"
        nameOf={({ title }) => title}
        field={(name, value, theirs) => ({
          label: t(INQUIRY_FIELDS[name as keyof InquiryValues]),
          text: words(name, value, theirs),
        })}
      >
        {base ? (
          <p>
            {t("customer")}:{" "}
            {can("customers:read") ? (
              <Link to={path(`/customers/${base.customer_id}`)}>
                {base.customer_code} {base.customer_name}
              </Link>
            ) : (
              `${base.customer_code} ${base.customer_name}`
            )}
          </p>
        ) : (
          <RecordField
            name="customer_id"
            label={t("customer")}
            queryKey={key("customers")}
            find={findCustomers}
            record={props.customer}
            onChosen={setChosen}
          />
        )}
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
                filterOption={(typed, option) =>
                  Boolean(option?.value.toLowerCase().includes(typed.toLowerCase()))
                }
                maxLength={100}
              />
            </Form.Item>
            <Form.Item name="customer_reference" label={t("inquiry.reference")}>
              <Input autoComplete="off" maxLength={100} />
            </Form.Item>
            <Form.Item
              name="code"
              label={t("vendor.code")}
              extra={base ? undefined : t("item.code.hint")}
              validateTrigger="onSubmit"
              rules={base && [{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoComplete="off" maxLength={60} />
            </Form.Item>
          </div>
          <div>
            <Form.Item name="status" label={t("customer.status")}>
              <Select
                options={Object.entries(INQUIRY_STATUSES).map(([value, text]) => ({
                  value,
                  label: t(text),
                }))}
              />
            </Form.Item>
            {lost && (
              <Form.Item
                name="lost_reason"
                label={t("inquiry.lostReason")}
                validateTrigger="onSubmit"
                rules={[{ required: true, whitespace: true, message: t("required") }]}
              >
                <Input autoComplete="off" maxLength={200} />
              </Form.Item>
            )}
            {day("received_on", true)}
            {day("wanted_on")}
            <Form.Item
              name="manager_id"
              label={t("customer.manager")}
              extra={base ? undefined : t("customer.manager.hint")}
            >
              <Select allowClear showSearch optionFilterProp="label" options={people} />
            </Form.Item>
          </div>
        </div>
        <InquiryLineFields
          editable={editable}
          known={known}
          onItem={(item) => setItems((before) => [...before, item])}
          onFilled={editor.noticeChange}
        />
        <Form.Item name="notes" label={t("vendor.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
      </RecordPage>
      {base && can("quotations:read") && <QuotationsOf inquiry={base} unsaved={editor.changed} />}
    </>
  );
}

const itemsBy = (items: LineItem[]) => new Map(items.map((item) => [item.id, item]));

interface Wanted {
  requirement: string;
  item_id?: string | null;
  unit_id?: string | null;
  quantities: string | string[];
}

/** To read, for when somebody else has saved the inquiry meanwhile. */
function Lines(props: {
  lines: Wanted[];
  known: Map<string, LineItem>;
  units: { id: string; name: string }[];
}) {
  const decimal = useDecimal();
  const text = ({ quantities }: Wanted) =>
    typeof quantities === "string"
      ? quantities
      : quantities.map((quantity) => decimal(quantity)).join(", ");
  return (
    <ol className="inquiry-lines">
      {props.lines.map((line, index) => {
        const code = props.known.get(line.item_id ?? "")?.code;
        const unit = props.units.find(({ id }) => id === line.unit_id)?.name;
        return (
          <li key={index}>
            {line.requirement}
            {code && ` (${code})`}: {text(line)} {unit}
          </li>
        );
      })}
    </ol>
  );
}
