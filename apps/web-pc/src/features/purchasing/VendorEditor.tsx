import { call, type components } from "@mrp/api-client";
import { EmailField } from "@mrp/ui";
import { Form, Input } from "antd";

import { CountryField, useCountryName, WholeField } from "../../components/fields";
import { ContactFields, CurrencyField, PaymentFields, People } from "../../components/party";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { clean, EMPTY, valuesOf, VENDOR_FIELDS, type Values, type Vendor } from "./fields";
import { PurchasesOfVendor } from "./PurchasePages";
import { PurchaseTermsOfVendor } from "./PurchaseTerms";

type Contacts = Vendor["contacts"];

const params = ({ id, version }: EditedRecord) => ({
  path: { vendor_id: id },
  header: { "if-match": `"${version}"` },
});

/** PG-PUR-06, a vendor or a new one (FR-VEN-01 to 03). */
export function VendorEditor(props: { vendor?: Vendor }) {
  const t = useT();
  const { api, can } = useCompany();
  const countryName = useCountryName();
  const editor = useRecordEditor<Vendor, Values>({
    record: props.vendor,
    initial: () => EMPTY,
    valuesOf,
    clean,
    list: "vendors",
    dependents: ["purchase-terms"],
    saved: t("vendor.saved"),
    requests: {
      read: (id) =>
        call(api.GET("/api/v1/vendors/{vendor_id}", { params: { path: { vendor_id: id } } })),
      create: (values, submissionKey) => {
        const filled = Object.entries(clean(values)).filter(([, value]) => value != null);
        const body = Object.fromEntries(filled) as unknown as components["schemas"]["NewVendor"];
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/vendors", { params: { header }, body }));
      },
      change: (vendor, body) =>
        call(api.PATCH("/api/v1/vendors/{vendor_id}", { params: params(vendor), body })),
      remove: (vendor) =>
        call(api.DELETE("/api/v1/vendors/{vendor_id}", { params: params(vendor) })),
      restore: (vendor) =>
        call(api.POST("/api/v1/vendors/{vendor_id}/restore", { params: params(vendor) })),
    },
  });
  const { base, initial, form } = editor;
  const thai = (Form.useWatch("country", form) ?? initial.country) === "TH";
  const paymentDays = Form.useWatch("payment_days", form) ?? initial.payment_days;

  const line = (name: keyof typeof VENDOR_FIELDS, longest: number, extra?: string) => (
    <Form.Item name={name} label={t(VENDOR_FIELDS[name])} extra={extra}>
      <Input autoComplete="off" maxLength={longest} />
    </Form.Item>
  );
  const words = (field: string, value: unknown) => {
    if (value == null || value === "") return "–";
    if (field === "contacts") return <People contacts={value as Contacts} />;
    if (field === "country") return countryName(value as string);
    if (field === "payment_from") return t(`vendor.paymentFrom.${value as string}` as TextKey);
    return String(value);
  };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="vendor"
        field={(name, value) => ({
          label: t(VENDOR_FIELDS[name as keyof Values]),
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
            <CurrencyField />
            <WholeField
              name="lead_time_days"
              label={t("vendor.leadTime")}
              extra={t("vendor.leadTime.hint")}
              most={999}
              unit={t("days")}
            />
            <PaymentFields days={paymentDays} />
            {line("address_line1", 200)}
            {line("address_line2", 200)}
            {line("district", 100)}
            {line("province", 100)}
            {line("postcode", 20)}
          </div>
        </div>
        <ContactFields editable={editor.editable} />
        <Form.Item name="notes" label={t("vendor.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
      </RecordPage>
      {base && <PurchaseTermsOfVendor vendor={base} />}
      {base && can("purchase_orders:read") && <PurchasesOfVendor vendor={base} />}
    </>
  );
}
