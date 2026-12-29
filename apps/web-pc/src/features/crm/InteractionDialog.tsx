import { call, type components } from "@mrp/api-client";
import { FormDialog, useSend, useSubmissionKey } from "@mrp/ui";
import { AutoComplete, Form, Input, Select } from "antd";
import { useState } from "react";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { DayField } from "./DayField";
import {
  fromLocalMoment,
  KINDS,
  localMoment,
  STATUSES,
  type Customer,
  type Interaction,
  type Status,
} from "./fields";

type Schemas = components["schemas"];
interface Values {
  kind: Interaction["kind"];
  happened_at: string;
  contact_name?: string;
  text: string;
  next_contact_on?: string;
  status?: Status;
}

/** PG-CRM-04: a call, a visit or a message; a new one also says what comes next. */
export function InteractionDialog(props: {
  customer: Pick<Customer, "id" | "status" | "next_contact_on" | "is_due" | "contacts">;
  interaction?: Interaction;
  onSaved: (customer: Customer) => void;
  onClose: () => void;
}) {
  const { customer, interaction, onSaved, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const send = useSend(key("interactions"));
  const submissionKey = useSubmissionKey();
  const [initial] = useState<Values>(() =>
    interaction
      ? {
          kind: interaction.kind,
          happened_at: localMoment(new Date(interaction.happened_at)),
          contact_name: interaction.contact_name ?? "",
          text: interaction.text,
        }
      : {
          kind: "call",
          happened_at: localMoment(new Date()),
          contact_name: "",
          text: "",
          // the day that has come is over with this contact
          next_contact_on: (!customer.is_due && customer.next_contact_on) || "",
          status: customer.status,
        },
  );

  const save = async (values: Values) => {
    const contact_name = values.contact_name?.trim() || null;
    const said = { kind: values.kind, text: values.text.trim(), contact_name };
    // the minute that the dialog was opened in is "now" for the server
    const moment = values.happened_at !== initial.happened_at && {
      happened_at: fromLocalMoment(values.happened_at),
    };
    if (interaction) {
      const params = {
        path: { interaction_id: interaction.id },
        header: { "if-match": `"${interaction.version}"` },
      };
      const body: Schemas["InteractionChange"] = { ...said, ...moment };
      onSaved(await send(api.PATCH("/api/v1/interactions/{interaction_id}", { params, body })));
    } else {
      const body: Schemas["NewInteraction"] = {
        ...said,
        ...moment,
        next_contact_on: values.next_contact_on || null,
        ...(values.status !== customer.status && { status: values.status }),
      };
      const params = {
        path: { customer_id: customer.id },
        header: { "idempotency-key": submissionKey(body) },
      };
      onSaved(
        await send(
          api.POST("/api/v1/customers/{customer_id}/interactions", {
            params,
            body,
          }),
        ),
      );
    }
    onClose();
  };
  return (
    <FormDialog<Values>
      title={t(interaction ? "interaction.edit" : "interaction.new")}
      action={t("interaction.save")}
      initialValues={initial}
      submit={save}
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
          options={Object.entries(KINDS).map(([value, text]) => ({
            value,
            label: t(text),
          }))}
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
              options={Object.entries(STATUSES).map(([value, text]) => ({
                value,
                label: t(text),
              }))}
            />
          </Form.Item>
        </>
      )}
    </FormDialog>
  );
}

/** For lists: reads the customer first, as they have no contacts. */
export async function readCustomer(
  api: ReturnType<typeof useCompany>["api"],
  id: string,
): Promise<Customer> {
  return call(
    api.GET("/api/v1/customers/{customer_id}", {
      params: { path: { customer_id: id } },
    }),
  );
}
