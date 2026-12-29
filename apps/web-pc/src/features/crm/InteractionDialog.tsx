import { call, type components } from "@mrp/api-client";
import { fromMomentField, momentField, useMoment, useSend } from "@mrp/ui";
import { AutoComplete, Form, Input, Select } from "antd";
import { useState } from "react";

import { textOrNull } from "../../components/partyValues";
import { RecordDialog } from "../../components/RecordDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { DayField } from "./DayField";
import { KINDS, STATUSES, type Customer, type Interaction, type Status } from "./fields";

type Schemas = components["schemas"];
/** Empty fields are "". The last two are there for a new one only. */
interface Values {
  kind: Interaction["kind"];
  happened_at: string;
  contact_name: string;
  text: string;
  next_contact_on?: string;
  status?: Status;
}
/** What the dialog itself has set of the customer. */
export type Decided = ("status" | "next_contact_on")[];

const valuesOf = (interaction: Interaction): Values => ({
  kind: interaction.kind,
  happened_at: momentField(interaction.happened_at),
  contact_name: interaction.contact_name ?? "",
  text: interaction.text,
});
const clean = (values: Values): Values => ({
  ...values,
  contact_name: values.contact_name?.trim() ?? "",
  text: values.text.trim(),
});
/** As the server takes them; only what `values` has. */
const bodyOf = ({ kind, text, contact_name, happened_at }: Partial<Values>) => ({
  ...(kind !== undefined && { kind }),
  ...(text !== undefined && { text }),
  ...(contact_name !== undefined && { contact_name: textOrNull(contact_name) }),
  ...(happened_at !== undefined && { happened_at: fromMomentField(happened_at) }),
});

/** PG-CRM-04: a call, a visit or a message; a new one also says what comes next. */
export function InteractionDialog(props: {
  customer: Pick<Customer, "id" | "status" | "next_contact_on" | "is_due" | "contacts">;
  interaction?: Interaction;
  onSaved: (customer: Customer, decided: Decided) => void;
  onClose: () => void;
}) {
  const { customer, interaction, onSaved, onClose } = props;
  const t = useT();
  const moment = useMoment();
  const { api, key } = useCompany();
  const send = useSend(key("interactions"));
  const [opened] = useState(() => new Date().toISOString());
  const [initial] = useState<Values>(() => ({
    kind: "call",
    happened_at: momentField(opened),
    contact_name: "",
    text: "",
    // the day that has come is over with this contact
    next_contact_on: (!customer.is_due && customer.next_contact_on) || "",
    status: customer.status,
  }));

  const create = async (values: Values, submissionKey: string) => {
    // only what was changed here: somebody else may have set another day meanwhile
    const next_contact_on = values.next_contact_on || "";
    const decided: Decided = [
      ...(values.status !== initial.status ? ["status" as const] : []),
      ...(next_contact_on !== initial.next_contact_on ? ["next_contact_on" as const] : []),
    ];
    const body = {
      ...bodyOf(values),
      // with its seconds, as long as nobody has chosen another moment
      ...(values.happened_at === initial.happened_at && { happened_at: opened }),
      ...(decided.includes("status") && { status: values.status }),
      ...(decided.includes("next_contact_on") && { next_contact_on: next_contact_on || null }),
    } as Schemas["NewInteraction"];
    const params = {
      path: { customer_id: customer.id },
      header: { "idempotency-key": submissionKey },
    };
    const path = "/api/v1/customers/{customer_id}/interactions";
    onSaved(await send(api.POST(path, { params, body })), decided);
  };
  const text = (value?: string) => value || "–";
  return (
    <RecordDialog<Interaction, Values>
      title={t(interaction ? "interaction.edit" : "interaction.new")}
      action={t("interaction.save")}
      record={interaction}
      initialValues={initial}
      valuesOf={valuesOf}
      clean={clean}
      create={create}
      change={async ({ id, version }, changes) => {
        const params = { path: { interaction_id: id }, header: { "if-match": `"${version}"` } };
        const body = bodyOf(changes);
        onSaved(
          await send(api.PATCH("/api/v1/interactions/{interaction_id}", { params, body })),
          [],
        );
      }}
      read={async () => {
        const params = { path: { interaction_id: interaction!.id } };
        return [await call(api.GET("/api/v1/interactions/{interaction_id}", { params }))];
      }}
      fields={{
        text: { label: t("interaction.text"), show: text },
        kind: { label: t("interaction.kind"), show: (kind) => t(KINDS[kind]) },
        contact_name: { label: t("interaction.contact"), show: text },
        happened_at: {
          label: t("interaction.when"),
          show: (at) => moment(fromMomentField(at)),
        },
      }}
      onClose={onClose}
    >
      <Form.Item
        name="text"
        label={t("interaction.text")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 3, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
      <Form.Item name="kind" label={t("interaction.kind")}>
        <Select
          options={Object.entries(KINDS).map(([value, label]) => ({ value, label: t(label) }))}
        />
      </Form.Item>
      <Form.Item name="contact_name" label={t("interaction.contact")}>
        <AutoComplete
          options={customer.contacts.map(({ name }) => ({ value: name }))}
          filterOption={(typed, option) =>
            Boolean(option?.value.toLowerCase().includes(typed.toLowerCase()))
          }
          maxLength={100}
        />
      </Form.Item>
      <Form.Item
        name="happened_at"
        label={t("interaction.when")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Input type="datetime-local" min="2000-01-01T00:00" />
      </Form.Item>
      {!interaction && (
        <>
          <DayField name="next_contact_on" label={t("customer.nextContact")} />
          <Form.Item name="status" label={t("customer.status")}>
            <Select
              options={Object.entries(STATUSES).map(([value, label]) => ({
                value,
                label: t(label),
              }))}
            />
          </Form.Item>
        </>
      )}
    </RecordDialog>
  );
}
