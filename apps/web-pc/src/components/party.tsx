import { EmailField } from "@mrp/ui";
import { Button, Form, Input, Select } from "antd";

import { useT } from "../i18n";
import { WholeField } from "./fields";
import "./party.css";
import { CURRENCIES } from "./partyValues";

/** People to read, for when somebody else has saved the record meanwhile. */
export function People(props: {
  contacts: { [K in "name" | "job_title" | "phone" | "email"]?: string | null }[];
}) {
  if (props.contacts.length === 0) return "–";
  return props.contacts.map(({ name, job_title, phone, email }, index) => (
    <div key={index}>{[name, job_title, phone, email].filter(Boolean).join(", ")}</div>
  ));
}

/** The people at a customer or vendor, as a list in its form. */
export function ContactFields({ editable }: { editable: boolean }) {
  const t = useT();
  return (
    <Form.Item label={t("vendor.contacts")}>
      <Form.List name="contacts">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key, name: index }) => {
              const n = index + 1;
              const line = (field: string, label: string, longest: number, required = false) => (
                <Form.Item
                  name={[index, field]}
                  validateTrigger="onSubmit"
                  rules={
                    required ? [{ required, whitespace: true, message: t("required") }] : undefined
                  }
                >
                  <Input
                    aria-label={`${label} ${n}`}
                    placeholder={label}
                    autoComplete="off"
                    maxLength={longest}
                  />
                </Form.Item>
              );
              return (
                <div key={key} className="contact">
                  {line("name", t("vendor.contact.name"), 100, true)}
                  {line("job_title", t("vendor.contact.title"), 100)}
                  {line("phone", t("vendor.phone"), 50)}
                  <EmailField
                    name={[index, "email"]}
                    label={`${t("email")} ${n}`}
                    placeholder={t("email")}
                    hideLabel
                    optional
                  />
                  {editable && (
                    <Button
                      type="text"
                      aria-label={t("vendor.contact.remove", { n })}
                      onClick={() => remove(index)}
                    >
                      ×
                    </Button>
                  )}
                </div>
              );
            })}
            {editable && fields.length < 50 && (
              <Button type="dashed" onClick={() => add({ name: "" })}>
                {t("vendor.contact.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

export function CurrencyField() {
  const t = useT();
  return (
    <Form.Item name="currency" label={t("vendor.currency")}>
      <Select showSearch options={CURRENCIES.map((value) => ({ value, label: value }))} />
    </Form.Item>
  );
}

/** "30 days, counted from the end of the month of the invoice" */
export function PaymentFields({ days }: { days: string }) {
  const t = useT();
  return (
    <>
      <WholeField name="payment_days" label={t("vendor.paymentDays")} most={365} unit={t("days")} />
      {days.trim() !== "" && (
        <Form.Item name="payment_from" label={t("vendor.paymentFrom")}>
          <Select
            options={(["invoice_date", "end_of_month"] as const).map((value) => ({
              value,
              label: t(`vendor.paymentFrom.${value}`),
            }))}
          />
        </Form.Item>
      )}
    </>
  );
}
