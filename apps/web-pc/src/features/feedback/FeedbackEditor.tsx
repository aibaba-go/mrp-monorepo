import { call } from "@mrp/api-client";
import {
  dayFromToday,
  ErrorAlert,
  QueryView,
  useDay,
  useDecimal,
  useDialog,
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Form, Input, Select, Space, Typography } from "antd";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { RecordSelect } from "../../components/fields";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useManagers } from "../crm/queries";
import "./feedback.css";
import { FinishDialog, GoodsDialog, kindOptions } from "./FeedbackDialogs";
import { FeedbackStatusTag } from "./FeedbackPages";
import {
  cleanFeedback,
  FEEDBACK_FIELDS,
  feedbackValues,
  KINDS,
  SOLUTIONS,
  type Feedback,
  type FeedbackValues,
  type Kind,
  type Solution,
} from "./fields";

const params = ({ id, version }: EditedRecord) => ({
  path: { feedback_id: id },
  header: { "if-match": `"${version}"` },
});
type Answer = Omit<Feedback, "deleted">;
const whole = (feedback: Answer): Feedback => ({ ...feedback, deleted: false });
const stays = () =>
  Promise.reject(new Error("feedback begins at an order, and is deleted for good"));

/** PG-FBK-02: what a customer has said, and what is done about it (FR-FBK-01, 03). */
export function FeedbackEditor(props: { feedback: Feedback }) {
  const t = useT();
  const { api, can } = useCompany();
  const day = useDay();
  const managers = useManagers();
  const submissionKey = useSubmissionKey();
  const { dialog, open, close } = useDialog<"finish" | "goods">();
  const editor = useRecordEditor<Feedback, FeedbackValues>({
    record: props.feedback,
    initial: () => feedbackValues(props.feedback),
    valuesOf: feedbackValues,
    clean: cleanFeedback,
    locked: ({ status }) => status === "done",
    list: "feedback",
    dependents: ["feedback", "customer-orders"],
    saved: t("feedback.saved"),
    requests: {
      read: async (id) =>
        whole(
          await call(
            api.GET("/api/v1/feedback/{feedback_id}", { params: { path: { feedback_id: id } } }),
          ),
        ),
      create: stays,
      change: async (one, body) =>
        whole(
          await call(api.PATCH("/api/v1/feedback/{feedback_id}", { params: params(one), body })),
        ),
      remove: (one) => call(api.DELETE("/api/v1/feedback/{feedback_id}", { params: params(one) })),
      restore: stays,
    },
  });
  const { changed, editable } = editor;
  const base = editor.base!;

  const move = async (change: () => Promise<Answer>) => {
    await editor.orConflict({}, async () => editor.show(whole(await change())));
    close(); // also after a conflict, which has a dialog of its own
  };
  const act = (action: "start" | "reopen") => () =>
    move(() =>
      call(api.POST(`/api/v1/feedback/{feedback_id}/${action}`, { params: params(base) })),
    );
  const start = useSubmit(act("start"));
  const reopen = useSubmit(act("reopen"));
  const replace = useSubmit(() =>
    move(() =>
      call(
        api.POST("/api/v1/feedback/{feedback_id}/replacement", {
          params: {
            path: { feedback_id: base.id },
            header: {
              "idempotency-key": submissionKey({ replace: base.id, version: base.version }),
            },
          },
        }),
      ),
    ),
  );

  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });
  const words = (name: string, value: unknown, theirs: Feedback) => {
    if (value == null || value === "") return "–";
    if (name === "kind") return t(KINDS[value as Kind]);
    if (name === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    const codes: Record<string, string | null> = {
      replacement_id: theirs.replacement_code,
      manufacturing_order_id: theirs.manufacturing_order_code,
      bom_id: theirs.bom_code,
    };
    return name in codes ? (codes[name] ?? "–") : String(value);
  };
  const saveFirst = { disabled: changed, title: changed ? t("quotation.saveFirst") : undefined };
  const mayReplace =
    base.quantity && !base.replacement_id && can("customer_orders:create") && can("prices:read");
  return (
    <>
      <RecordPage
        editor={editor}
        texts="feedback"
        nameOf={({ customer_name }) => customer_name}
        tag={<FeedbackStatusTag status={base.status} />}
        actions={
          <>
            {editable && (
              <>
                {base.status === "open" && (
                  <Button loading={start.pending} {...saveFirst} onClick={() => void start.run()}>
                    {t("feedback.start")}
                  </Button>
                )}
                {mayReplace && (
                  <Button
                    loading={replace.pending}
                    {...saveFirst}
                    onClick={() => void replace.run()}
                  >
                    {t("feedback.replace")}
                  </Button>
                )}
                <Button type="primary" {...saveFirst} onClick={() => open("finish")}>
                  {t("feedback.finish")}
                </Button>
              </>
            )}
            {base.status === "done" && can("feedback:update") && (
              <Button loading={reopen.pending} onClick={() => void reopen.run()}>
                {t("feedback.reopen")}
              </Button>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(FEEDBACK_FIELDS[name as keyof FeedbackValues]),
          text: words(name, value, theirs),
        })}
      >
        <ErrorAlert error={start.error ?? reopen.error ?? replace.error} />
        <DocumentLinks feedback={base} />
        {base.solution && base.result && (
          <Alert
            type={base.status === "done" ? "success" : "info"}
            showIcon
            className="feedback-links"
            message={t(SOLUTIONS[base.solution]) + (base.done_at ? ` (${day(base.done_at)})` : "")}
            description={<div className="feedback-text feedback-result">{base.result}</div>}
          />
        )}
        <Fields feedback={base} people={people} />
      </RecordPage>
      <Goods
        feedback={base}
        unsaved={changed}
        onChange={editable && can("shipments:read") ? () => open("goods") : undefined}
      />
      {dialog === "finish" && (
        <FinishDialog
          name={base.code}
          suggested={base.solution ?? suggested(base)}
          result={base.result}
          onSave={(body) =>
            move(() =>
              call(
                api.POST("/api/v1/feedback/{feedback_id}/finish", { params: params(base), body }),
              ),
            )
          }
          onClose={close}
        />
      )}
      {dialog === "goods" && (
        <GoodsDialog
          orderId={base.order_id}
          goods={{
            shipment_id: base.shipment_id ?? undefined,
            shipment_line_id: base.shipment_line_id ?? undefined,
            quantity: base.quantity ?? "",
          }}
          onSave={(body) =>
            move(() =>
              call(api.PATCH("/api/v1/feedback/{feedback_id}", { params: params(base), body })),
            )
          }
          onClose={close}
        />
      )}
    </>
  );
}

/** What was linked says what was done. */
function suggested(one: Feedback): Solution | undefined {
  if (one.replacement_id) return "replacement";
  if (one.manufacturing_order_id) return "rework";
  return one.bom_id ? "bom_change" : undefined;
}

/** The number of a document, which leads there for those who may see it. */
function Document(props: { to: string; needs: string; code: string }) {
  const { can, path } = useCompany();
  return can(`${props.needs}:read`) ? (
    <Link to={path(props.to)}>{props.code}</Link>
  ) : (
    <>{props.code}</>
  );
}

function DocumentLinks({ feedback }: { feedback: Feedback }) {
  const t = useT();
  const one = feedback;
  const links: [string, string, string, string | null | undefined][] = [
    [t("order"), `/customer-orders/${one.order_id}`, "customer_orders", one.order_code],
    [t("shipment"), `/shipments/${one.shipment_id}`, "shipments", one.shipment_code],
    [
      t("feedback.replacement"),
      `/customer-orders/${one.replacement_id}`,
      "customer_orders",
      one.replacement_code,
    ],
    [
      t("production.order"),
      `/manufacturing-orders/${one.manufacturing_order_id}`,
      "manufacturing_orders",
      one.manufacturing_order_code,
    ],
    [t("log.kind.bom"), `/boms/${one.bom_id}`, "boms", one.bom_code],
  ];
  return (
    <Space size={[24, 4]} wrap className="feedback-links">
      {links.map(
        ([label, to, needs, code]) =>
          code && (
            <span key={label}>
              {label}: <Document to={to} needs={needs} code={code} />
            </span>
          ),
      )}
    </Space>
  );
}

function Fields(props: { feedback: Feedback; people: { value: string; label: string }[] }) {
  const { feedback, people } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const chosen = (id: string | null, code: string | null, name = "") =>
    id && code ? { id, code, name } : undefined;
  return (
    <div className="record-form__columns">
      <div>
        <Form.Item name="kind" label={t("feedback.kind")}>
          <Select options={kindOptions(t)} />
        </Form.Item>
        <Form.Item
          name="text"
          label={t("feedback.text")}
          validateTrigger="onSubmit"
          rules={[{ required: true, whitespace: true, message: t("required") }]}
        >
          <Input.TextArea autoSize={{ minRows: 4, maxRows: 16 }} maxLength={5000} />
        </Form.Item>
        <Form.Item
          name="reported_on"
          label={t("feedback.reportedOn")}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("required") }]}
        >
          <Input type="date" min="2000-01-01" max={dayFromToday()} />
        </Form.Item>
      </div>
      <div>
        <Form.Item name="manager_id" label={t("feedback.manager")}>
          <Select allowClear showSearch optionFilterProp="label" options={people} />
        </Form.Item>
        {can("customer_orders:read") && (
          <Form.Item name="replacement_id" label={t("feedback.replacement")}>
            <RecordSelect
              allowClear
              queryKey={key("customer-orders", "of", feedback.customer_id)}
              record={chosen(feedback.replacement_id, feedback.replacement_code)}
              find={async (q) => {
                const query = { q, customer_id: feedback.customer_id };
                const { items } = await call(
                  api.GET("/api/v1/customer-orders", { params: { query } }),
                );
                return items
                  .filter(({ id }) => id !== feedback.order_id)
                  .map(({ id, code, customer_reference }) => ({
                    ...{ id, code, name: customer_reference ?? "" },
                  }));
              }}
            />
          </Form.Item>
        )}
        {can("manufacturing_orders:read") && (
          <Form.Item name="manufacturing_order_id" label={t("production.order")}>
            <RecordSelect
              allowClear
              queryKey={key("manufacturing-orders", "any")}
              record={chosen(feedback.manufacturing_order_id, feedback.manufacturing_order_code)}
              find={async (q) =>
                (
                  await call(api.GET("/api/v1/manufacturing-orders", { params: { query: { q } } }))
                ).items.map(({ id, code, item_name }) => ({ id, code, name: item_name }))
              }
            />
          </Form.Item>
        )}
        {can("boms:read") && (
          <Form.Item name="bom_id" label={t("log.kind.bom")}>
            <RecordSelect
              allowClear
              queryKey={key("boms", "any")}
              record={chosen(feedback.bom_id, feedback.bom_code)}
              find={async (q) =>
                (await call(api.GET("/api/v1/boms", { params: { query: { q } } }))).items.map(
                  ({ id, code, item_name }) => ({ id, code, name: item_name }),
                )
              }
            />
          </Form.Item>
        )}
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
  );
}

/** Which goods it is about, and where they came from (FR-FBK-02). */
function Goods(props: { feedback: Feedback; unsaved: boolean; onChange?: () => void }) {
  const { feedback, unsaved, onChange } = props;
  const t = useT();
  const { api, key } = useCompany();
  const decimal = useDecimal();
  const source = useQuery({
    queryKey: key("feedback", "source", feedback.id, feedback.shipment_line_id ?? ""),
    queryFn: () =>
      call(
        api.GET("/api/v1/feedback/{feedback_id}/source", {
          params: { path: { feedback_id: feedback.id } },
        }),
      ),
    enabled: Boolean(feedback.lot_id),
  });
  const { item_id, description, quantity, unit_name, lot_id, lot_code } = feedback;
  const facts: [string, ReactNode][] = [];
  if (description)
    facts.push([
      t("inquiry.requirement"),
      item_id ? (
        <Document to={`/items/${item_id}`} needs="items" code={description} />
      ) : (
        description
      ),
    ]);
  if (quantity) facts.push([t("feedback.quantity"), `${decimal(quantity)} ${unit_name}`]);
  if (lot_id && lot_code)
    facts.push([t("lot"), <Document to={`/lots/${lot_id}`} needs="stock" code={lot_code} />]);
  return (
    <section className="stock-section" aria-label={t("order.goods")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("order.goods")}</Typography.Title>
        {onChange && (
          <Button
            disabled={unsaved}
            title={unsaved ? t("quotation.saveFirst") : undefined}
            onClick={onChange}
          >
            {t("feedback.goods.change")}
          </Button>
        )}
      </div>
      {facts.length === 0 ? (
        <Typography.Text type="secondary">{t("feedback.goods.none")}</Typography.Text>
      ) : (
        <Facts facts={facts} />
      )}
      {lot_id && (
        <QueryView query={source}>
          {({ made, bought, others }) => (
            <Facts
              facts={[
                ...(made
                  ? ([
                      [
                        t("feedback.source.made"),
                        <Document
                          to={`/manufacturing-orders/${made.order_id}`}
                          needs="manufacturing_orders"
                          code={made.code}
                        />,
                      ],
                    ] as [string, ReactNode][])
                  : []),
                ...(made?.bom_id && made.bom_code
                  ? ([
                      [
                        t("log.kind.bom"),
                        <>
                          <Document to={`/boms/${made.bom_id}`} needs="boms" code={made.bom_code} />
                          {`, ${t("quotation.version", { n: made.bom_revision ?? "" })}`}
                        </>,
                      ],
                    ] as [string, ReactNode][])
                  : []),
                ...(bought
                  ? ([
                      [
                        t("feedback.source.bought"),
                        <>
                          <Document
                            to={`/purchase-orders/${bought.order_id}`}
                            needs="purchase_orders"
                            code={bought.code}
                          />
                          {bought.vendor_name && ` (${bought.vendor_name})`}
                        </>,
                      ],
                    ] as [string, ReactNode][])
                  : []),
                ...(others.length > 0
                  ? ([
                      [
                        t("feedback.source.others"),
                        <Space size={[16, 4]} wrap>
                          {others.map((one) => (
                            <span key={one.order_id}>
                              <Document
                                to={`/customer-orders/${one.order_id}`}
                                needs="customer_orders"
                                code={one.code}
                              />{" "}
                              {one.customer_name}
                            </span>
                          ))}
                        </Space>,
                      ],
                    ] as [string, ReactNode][])
                  : []),
              ]}
            />
          )}
        </QueryView>
      )}
    </section>
  );
}

function Facts({ facts }: { facts: [string, ReactNode][] }) {
  return (
    <dl className="feedback-facts">
      {facts.map(([name, value]) => (
        <div key={name} className="feedback-fact">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
