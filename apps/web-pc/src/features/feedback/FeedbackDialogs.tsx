import { call } from "@mrp/api-client";
import { dayFromToday, FormDialog, useDecimal, useSubmissionKey } from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Form, Input, Select } from "antd";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { isDecimal, plainNumber } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useManagers } from "../crm/queries";
import { KINDS, SOLUTIONS, type Kind, type Solution } from "./fields";

interface GoodsValues {
  shipment_id?: string;
  shipment_line_id?: string;
  quantity?: string;
}
interface NewValues extends GoodsValues {
  kind: Kind;
  text: string;
  reported_on: string;
  manager_id?: string;
}

const cleanGoods = ({ shipment_id, shipment_line_id, quantity }: GoodsValues) => ({
  shipment_id: shipment_id ?? null,
  shipment_line_id: shipment_line_id ?? null,
  quantity: (shipment_line_id && plainNumber(quantity ?? "")) || null,
});

export const kindOptions = (t: ReturnType<typeof useT>) =>
  Object.entries(KINDS).map(([value, text]) => ({ value, label: t(text) }));

/** Which shipment, which goods of it, and how many of them (FR-FBK-01). */
function GoodsFields({ orderId }: { orderId: string }) {
  const t = useT();
  const decimal = useDecimal();
  const { api, key } = useCompany();
  const form = Form.useFormInstance<GoodsValues>();
  const shipment_id = Form.useWatch("shipment_id", form);
  const line_id = Form.useWatch("shipment_line_id", form);
  const query = { order_id: orderId, page_size: 100 };
  const shipments = useQuery({
    queryKey: key("shipments", "list", "of", orderId, "all"),
    queryFn: () => call(api.GET("/api/v1/shipments", { params: { query } })),
  });
  const shipment = useQuery({
    queryKey: key("shipments", "goods", shipment_id ?? ""),
    queryFn: () =>
      call(
        api.GET("/api/v1/shipments/{shipment_id}", {
          params: { path: { shipment_id: shipment_id! } },
        }),
      ),
    enabled: Boolean(shipment_id),
  });
  const left = (shipments.data?.items ?? []).filter(({ shipped_at }) => shipped_at);
  const lines = shipment_id ? (shipment.data?.lines ?? []) : [];
  const line = lines.find(({ id }) => id === line_id);
  const amount = (one: { quantity: string; unit_name: string }) =>
    `${decimal(one.quantity)} ${one.unit_name}`;
  return (
    <>
      <Form.Item name="shipment_id" label={t("shipment")}>
        <Select
          allowClear
          loading={shipments.isPending}
          options={left.map(({ id, code }) => ({ value: id, label: code }))}
          onChange={() => form.setFieldsValue({ shipment_line_id: undefined, quantity: "" })}
        />
      </Form.Item>
      <Form.Item name="shipment_line_id" label={t("order.goods")}>
        <Select
          allowClear
          disabled={!shipment_id}
          loading={Boolean(shipment_id) && shipment.isPending}
          options={lines.map((one) => ({
            value: one.id,
            label: `${one.description}${one.lot_code ? ` (${one.lot_code})` : ""}: ${amount(one)}`,
          }))}
        />
      </Form.Item>
      <Form.Item
        name="quantity"
        label={t("feedback.quantity")}
        extra={line && t("feedback.quantity.most", { most: amount(line) })}
        validateTrigger="onSubmit"
        rules={[
          {
            validator: (_, text?: string) =>
              !line_id || !text || (isDecimal(text) && Number(plainNumber(text)) > 0)
                ? Promise.resolve()
                : Promise.reject(new Error(t("feedback.quantity.wrong"))),
          },
        ]}
      >
        <Input autoComplete="off" disabled={!line_id} />
      </Form.Item>
    </>
  );
}

/** Writes down what a customer has said, and goes there. */
export function NewFeedback(props: {
  orderId: string;
  /** What is known already. */
  shipmentId?: string;
  text?: string | null;
  onClose: () => void;
}) {
  const { orderId, shipmentId, text, onClose } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const managers = useManagers();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const [made, setMade] = useState<string>();
  // only then: the dialog would ask what is to happen with what was typed
  useEffect(() => {
    if (made) void navigate(path(`/feedback/${made}`));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  if (made) return null;
  return (
    <FormDialog<NewValues>
      title={t("feedback.new")}
      action={t("feedback.save")}
      initialValues={{
        ...{ kind: "quality", text: text ?? "", reported_on: dayFromToday() },
        ...{ shipment_id: shipmentId, quantity: "" },
      }}
      submit={async (values) => {
        const body = {
          ...{ order_id: orderId, kind: values.kind, text: values.text.trim() },
          ...{ reported_on: values.reported_on || null, manager_id: values.manager_id ?? null },
          ...cleanGoods(values),
        };
        const params = { header: { "idempotency-key": submissionKey(body) } };
        const { id } = await call(api.POST("/api/v1/feedback", { params, body }));
        void queryClient.invalidateQueries({ queryKey: key("feedback") });
        void queryClient.invalidateQueries({ queryKey: key("customer-orders") });
        setMade(id);
      }}
      onClose={onClose}
    >
      <Form.Item name="kind" label={t("feedback.kind")}>
        <Select options={kindOptions(t)} />
      </Form.Item>
      <Form.Item
        name="text"
        label={t("feedback.text")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 3, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
      {can("shipments:read") && <GoodsFields orderId={orderId} />}
      <Form.Item name="reported_on" label={t("feedback.reportedOn")}>
        <Input type="date" min="2000-01-01" max={dayFromToday()} />
      </Form.Item>
      {can("customers:read") && (
        <Form.Item name="manager_id" label={t("feedback.manager")}>
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            options={(managers.data ?? [])
              .filter(({ active }) => active)
              .map(({ id, name }) => ({ value: id, label: name }))}
          />
        </Form.Item>
      )}
    </FormDialog>
  );
}

export function GoodsDialog(props: {
  orderId: string;
  goods: GoodsValues;
  onSave: (goods: ReturnType<typeof cleanGoods>) => Promise<unknown>;
  onClose: () => void;
}) {
  const t = useT();
  return (
    <FormDialog<GoodsValues>
      title={t("feedback.goods.change")}
      action={t("feedback.goods.save")}
      initialValues={props.goods}
      submit={(values) => props.onSave(cleanGoods(values))}
      onClose={props.onClose}
    >
      <GoodsFields orderId={props.orderId} />
    </FormDialog>
  );
}

/** What was done about it (FR-FBK-03). */
export function FinishDialog(props: {
  name: string;
  suggested?: Solution;
  result: string | null;
  onSave: (body: { solution: Solution; result: string }) => Promise<unknown>;
  onClose: () => void;
}) {
  const t = useT();
  return (
    <FormDialog<{ solution: Solution; result: string }>
      title={t("feedback.finish.title", { name: props.name })}
      action={t("feedback.finish")}
      initialValues={{ solution: props.suggested, result: props.result ?? "" }}
      submit={({ solution, result }) => props.onSave({ solution, result: result.trim() })}
      onClose={props.onClose}
    >
      <Form.Item
        name="solution"
        label={t("feedback.solution")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Select
          options={Object.entries(SOLUTIONS).map(([value, text]) => ({ value, label: t(text) }))}
        />
      </Form.Item>
      <Form.Item
        name="result"
        label={t("feedback.result")}
        extra={t("feedback.result.hint")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 3, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
    </FormDialog>
  );
}
