import { call, type components } from "@mrp/api-client";
import { EmailField } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Form, Input, Select } from "antd";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { CountryField, useCountryName } from "../../components/fields";
import { ContactFields, CurrencyField, PaymentFields, People } from "../../components/party";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { DayField } from "./DayField";
import {
  clean,
  CUSTOMER_FIELDS,
  EMPTY,
  NEW_ADDRESS,
  STATUSES,
  valuesOf,
  type Address,
  type Customer,
  type Values,
} from "./fields";
import { InquiriesOfCustomer } from "./InquiryPages";
import { Interactions } from "./Interactions";
import { readCustomer, useManagers } from "./queries";

type Schemas = components["schemas"];

const params = ({ id, version }: EditedRecord) => ({
  path: { customer_id: id },
  header: { "if-match": `"${version}"` },
});

/** PG-CRM-02, a customer or a new one (FR-CRM-01, 02, 11). */
export function CustomerEditor(props: { customer?: Customer }) {
  const t = useT();
  const { api, can } = useCompany();
  const countryName = useCountryName();
  const managers = useManagers();
  const editor = useRecordEditor<Customer, Values>({
    record: props.customer,
    initial: () => EMPTY,
    valuesOf,
    clean,
    list: "customers",
    dependents: ["customer-contacts"],
    saved: t("customer.saved"),
    requests: {
      read: (id) => readCustomer(api, id),
      create: (values, submissionKey) => {
        // without a choice the server takes the person who is signed in
        const filled = Object.entries(clean(values)).filter(([, value]) => value != null);
        const body = Object.fromEntries(filled) as unknown as Schemas["NewCustomer"];
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/customers", { params: { header }, body }));
      },
      change: (customer, body) =>
        call(
          api.PATCH("/api/v1/customers/{customer_id}", {
            params: params(customer),
            body,
          }),
        ),
      remove: (customer) =>
        call(
          api.DELETE("/api/v1/customers/{customer_id}", {
            params: params(customer),
          }),
        ),
      restore: (customer) =>
        call(
          api.POST("/api/v1/customers/{customer_id}/restore", {
            params: params(customer),
          }),
        ),
    },
  });
  const { base, initial, form, editable } = editor;
  const thai = (Form.useWatch("country", form) ?? initial.country) === "TH";
  const paymentDays = Form.useWatch("payment_days", form) ?? initial.payment_days;
  const choices = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base?.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base?.manager_id && !managers.data)
    choices.push({ value: base.manager_id, label: base.manager_name ?? "–" });

  const line = (name: keyof typeof CUSTOMER_FIELDS, longest: number, extra?: string) => (
    <Form.Item name={name} label={t(CUSTOMER_FIELDS[name])} extra={extra}>
      <Input autoComplete="off" maxLength={longest} />
    </Form.Item>
  );
  const words = (field: string, value: unknown) => {
    if (value == null || value === "") return "–";
    if (field === "contacts") return <People contacts={value as Customer["contacts"]} />;
    if (field === "addresses") return <Addresses addresses={value as Address[]} />;
    if (field === "country") return countryName(value as string);
    if (field === "status") return t(STATUSES[value as Customer["status"]]);
    if (field === "language") return t(`customer.language.${value as Customer["language"]}`);
    if (field === "manager_id") return choices.find((c) => c.value === value)?.label ?? "–";
    if (field === "payment_from") return t(`vendor.paymentFrom.${value as string}` as TextKey);
    return String(value);
  };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="customer"
        field={(name, value) => ({
          label: t(CUSTOMER_FIELDS[name as keyof Values]),
          text: words(name, value),
        })}
      >
        <div className="record-form__columns">
          <div>
            <Form.Item
              name="name"
              label={t("vendor.name")}
              validateTrigger="onSubmit"
              rules={[{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoFocus={!base} autoComplete="off" maxLength={200} />
            </Form.Item>
            {!base && <SameName />}
            {line("other_name", 200, t("vendor.otherName.hint"))}
            <Form.Item
              name="code"
              label={t("vendor.code")}
              extra={base ? undefined : t("item.code.hint")}
              validateTrigger="onSubmit"
              rules={base && [{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoComplete="off" maxLength={60} />
            </Form.Item>
            <CountryField name="country" label={t("vendor.country")} />
            {line("tax_id", 50, thai ? t("vendor.taxId.hint") : undefined)}
            {thai && line("branch_code", 5, t("vendor.branch.hint"))}
            {line("phone", 50)}
            <EmailField name="email" label={t("email")} optional />
            {line("website", 300)}
          </div>
          <div>
            <Form.Item name="status" label={t("customer.status")}>
              <Select
                options={Object.entries(STATUSES).map(([value, text]) => ({
                  value,
                  label: t(text),
                }))}
              />
            </Form.Item>
            <Form.Item
              name="manager_id"
              label={t("customer.manager")}
              extra={base ? undefined : t("customer.manager.hint")}
            >
              <Select allowClear showSearch optionFilterProp="label" options={choices} />
            </Form.Item>
            <DayField name="next_contact_on" label={t("customer.nextContact")} />
            <Form.Item name="language" label={t("customer.language")}>
              <Select
                options={(["th", "en"] as const).map((value) => ({
                  value,
                  label: t(`customer.language.${value}`),
                }))}
              />
            </Form.Item>
            <CurrencyField />
            <Form.Item
              name="discount"
              label={t("customer.discount")}
              extra={t("customer.discount.hint")}
              validateTrigger="onSubmit"
              rules={[
                {
                  pattern: /^\s*(100(\.0{1,2})?|[0-9]{1,2}(\.[0-9]{1,2})?)?\s*$/,
                  message: t("customer.discount.wrong"),
                },
              ]}
            >
              <Input autoComplete="off" inputMode="decimal" suffix="%" />
            </Form.Item>
            <PaymentFields days={paymentDays} />
          </div>
        </div>
        <AddressFields editable={editable} />
        <ContactFields editable={editable} />
        <Form.Item name="notes" label={t("vendor.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
      </RecordPage>
      {base && can("inquiries:read") && <InquiriesOfCustomer customer={base} />}
      {base && (
        <Interactions
          customer={base}
          onChanged={(saved, decided) => {
            // a day that is over goes by itself, which is no reason to lose the one being typed
            const over = !saved.next_contact_on && !decided.includes("next_contact_on");
            editor.refreshed(saved, decided, over ? ["next_contact_on"] : []);
          }}
        />
      )}
    </>
  );
}

/** Two customers may have the same name, but mostly it is a mistake (AC-CRM-09). */
function SameName() {
  const t = useT();
  const { api, key, path } = useCompany();
  const typed = ((Form.useWatch("name") as string | undefined) ?? "").trim();
  const [name, setName] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setName(typed), 400);
    return () => clearTimeout(timer);
  }, [typed]);
  const { data } = useQuery({
    queryKey: key("customers", "named", name.toLowerCase()),
    queryFn: () =>
      call(
        api.GET("/api/v1/customers", {
          params: { query: { name, page_size: 3 } },
        }),
      ),
    enabled: name !== "",
  });
  if (name === "" || name !== typed || !data?.total) return null;
  return (
    <Alert
      type="warning"
      showIcon
      className="customer-same"
      message={
        <>
          {t("customer.sameName")}{" "}
          {data.items.map((customer) => (
            <Link key={customer.id} to={path(`/customers/${customer.id}`)}>
              {customer.code} {customer.name}{" "}
            </Link>
          ))}
        </>
      }
    />
  );
}

function Addresses({ addresses }: { addresses: Address[] }) {
  const t = useT();
  const nameOf = useCountryName();
  if (addresses.length === 0) return "–";
  return addresses.map((address, index) => {
    const { kind, is_default, recipient, line1, line2, district, province, postcode } = address;
    const parts = [recipient, line1, line2, district, province, postcode];
    return (
      <div key={index}>
        {t(`address.${kind}`)}
        {is_default && ` (${t("address.default")})`}:{" "}
        {[...parts, nameOf(address.country ?? "TH"), address.phone].filter(Boolean).join(", ")}
      </div>
    );
  });
}

function AddressFields({ editable }: { editable: boolean }) {
  const t = useT();
  return (
    <Form.Item label={t("customer.addresses")}>
      <Form.List name="addresses">
        {(fields, { add, remove }, { errors }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <fieldset key={key} className="address">
                <legend>{t("address.n", { n: index + 1 })}</legend>
                <OneAddress index={index} />
                {editable && (
                  <Button size="small" onClick={() => remove(index)}>
                    {t("address.remove", { n: index + 1 })}
                  </Button>
                )}
              </fieldset>
            ))}
            <Form.ErrorList errors={errors} />
            {editable && fields.length < 50 && (
              <Button type="dashed" onClick={() => add(NEW_ADDRESS)}>
                {t("address.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneAddress({ index }: { index: number }) {
  const t = useT();
  const form = Form.useFormInstance<Values>();
  const text = (name: string, label: string, longest: number, required = false) => (
    <Form.Item
      name={[index, name]}
      label={label}
      validateTrigger="onSubmit"
      rules={required ? [{ required, whitespace: true, message: t("required") }] : undefined}
    >
      <Input autoComplete="off" maxLength={longest} />
    </Form.Item>
  );
  /** There is one default of each kind: choosing another takes it away here. */
  const makeDefault = (chosen: boolean) => {
    if (!chosen) return;
    const all = form.getFieldValue("addresses") as Values["addresses"];
    all.forEach((address, other) => {
      if (other !== index && address.kind === all[index]!.kind && address.is_default)
        form.setFieldValue(["addresses", other, "is_default"], false);
    });
  };
  return (
    <div className="address__fields">
      <Form.Item name={[index, "kind"]} label={t("address.kind")}>
        <Select
          options={(["billing", "shipping", "other"] as const).map((value) => ({
            value,
            label: t(`address.${value}`),
          }))}
        />
      </Form.Item>
      {text("recipient", t("address.recipient"), 200)}
      {text("line1", t("vendor.address1"), 200, true)}
      {text("line2", t("vendor.address2"), 200)}
      {text("district", t("vendor.district"), 100)}
      {text("province", t("vendor.province"), 100)}
      {text("postcode", t("vendor.postcode"), 20)}
      <CountryField name={[index, "country"]} label={t("vendor.country")} />
      {text("phone", t("vendor.phone"), 50)}
      <Form.Item name={[index, "is_default"]} valuePropName="checked" label=" " colon={false}>
        <Checkbox onChange={(event) => makeDefault(event.target.checked)}>
          {t("address.isDefault")}
        </Checkbox>
      </Form.Item>
    </div>
  );
}
