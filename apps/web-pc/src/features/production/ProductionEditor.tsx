import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  DecimalField,
  ErrorAlert,
  StatusTag,
  useDay,
  useDecimal,
  useDialog,
  useSubmit,
} from "@mrp/ui";
import { Alert, Button, Descriptions, Form, Input, Select, Space, Table, Typography } from "antd";
import { Link } from "react-router";

import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  cleanProduction,
  PRODUCTION_FIELDS,
  PRODUCTION_STATUSES,
  productionValues,
  type Production,
  type ProductionInList,
  type ProductionValues,
} from "./fields";
import "./production.css";
import { FinishDialog, PartsDialog, ProductionParts } from "./ProductionParts";
import { useProductionManagers } from "./queries";

const params = ({ id, version }: EditedRecord) => ({
  path: { order_id: id },
  header: { "if-match": `"${version}"` },
});
const whole = (order: Omit<Production, "deleted">): Production => ({ ...order, deleted: false });
const TONES = {
  new: "neutral",
  in_progress: "warning",
  done: "success",
  canceled: "neutral",
} as const;

export function ProductionStatusTag(props: Pick<ProductionInList, "status" | "is_overdue">) {
  const t = useT();
  return (
    <>
      <StatusTag tone={TONES[props.status]}>{t(PRODUCTION_STATUSES[props.status])}</StatusTag>
      {props.is_overdue && (
        <>
          {" "}
          <StatusTag tone="warning">{t("order.overdue")}</StatusTag>
        </>
      )}
    </>
  );
}

type Dialog = "finish" | "parts" | "undo" | "cancel";

/** PG-MFG-03: a manufacturing order (FR-MFG-05 to 11, 18). */
export function ProductionEditor(props: { order: Production }) {
  const t = useT();
  const { api, can, path } = useCompany();
  const day = useDay();
  const managers = useProductionManagers();
  const { dialog, open, close } = useDialog<Dialog>();
  const editor = useRecordEditor<Production, ProductionValues>({
    record: props.order,
    initial: () => productionValues(props.order),
    valuesOf: productionValues,
    clean: cleanProduction,
    locked: ({ status }) => status === "done" || status === "canceled",
    list: "manufacturing-orders",
    dependents: ["stock", "customer-orders", "purchase-orders"],
    saved: t("production.saved"),
    requests: {
      read: async (id) =>
        whole(
          await call(
            api.GET("/api/v1/manufacturing-orders/{order_id}", {
              params: { path: { order_id: id } },
            }),
          ),
        ),
      create: () => Promise.reject(new Error("an order begins on another page")),
      change: async (order, body) =>
        whole(
          await call(
            api.PATCH("/api/v1/manufacturing-orders/{order_id}", { params: params(order), body }),
          ),
        ),
      remove: () => Promise.reject(new Error("an order is canceled instead")),
      restore: () => Promise.reject(new Error("an order is canceled instead")),
    },
  });
  const { form, changed, editable } = editor;
  const base = editor.base!;
  const { status, parts_state } = base;
  const isOpen = status === "new" || status === "in_progress";
  const mayUse = can("stock:create");

  const move = async (change: () => Promise<Omit<Production, "deleted">>) => {
    await editor.orConflict({}, async () => editor.show(whole(await change())));
    close(); // also after a conflict, which has a dialog of its own
  };
  const act = (action: "start" | "catch-up" | "undo-finish" | "cancel") =>
    move(() =>
      call(api.POST(`/api/v1/manufacturing-orders/{order_id}/${action}`, { params: params(base) })),
    );
  const start = useSubmit(() => act("start"));
  const catchUp = useSubmit(() => act("catch-up"));
  const onParts = (action: "book" | "release" | "use", part_id: string | null) =>
    move(() =>
      call(
        api.POST(`/api/v1/manufacturing-orders/{order_id}/${action}`, {
          params: params(base),
          body: { part_id },
        }),
      ),
    );

  const people = (managers.data ?? [])
    .filter(({ id, active }) => active || id === base.manager_id)
    .map(({ id, name }) => ({ value: id, label: name }));
  if (base.manager_id && !people.some(({ value }) => value === base.manager_id))
    people.push({ value: base.manager_id, label: base.manager_name ?? "–" });
  const words = (field: string, value: unknown, theirs: Production) => {
    if (value == null || value === "") return "–";
    if (field === "manager_id")
      return people.find((one) => one.value === value)?.label ?? theirs.manager_name ?? "–";
    return String(value);
  };
  const saveFirst = { disabled: changed, title: changed ? t("quotation.saveFirst") : undefined };
  const related = (order: { id: string; code: string }) => (
    <Link key={order.id} to={path(`/manufacturing-orders/${order.id}`)}>
      {order.code}
    </Link>
  );
  return (
    <>
      <RecordPage
        editor={editor}
        texts="production"
        nameOf={({ item_name }) => item_name}
        mayDelete={false}
        tag={<ProductionStatusTag status={status} is_overdue={base.is_overdue} />}
        actions={
          <>
            {editable && status === "new" && (
              <Button loading={start.pending} {...saveFirst} onClick={() => void start.run()}>
                {t("production.start")}
              </Button>
            )}
            {isOpen && mayUse && (
              <Button type="primary" {...saveFirst} onClick={() => open("finish")}>
                {t("production.finish")}
              </Button>
            )}
            {status === "done" && can("stock:delete") && (
              <Button onClick={() => open("undo")}>{t("production.undo")}</Button>
            )}
            {isOpen && can("manufacturing_orders:delete") && (
              <Button danger {...saveFirst} onClick={() => open("cancel")}>
                {t("order.cancel")}
              </Button>
            )}
          </>
        }
        field={(name, value, theirs) => ({
          label: t(PRODUCTION_FIELDS[name as keyof ProductionValues]),
          text: words(name, value, theirs),
        })}
      >
        <ErrorAlert error={start.error ?? catchUp.error} />
        {parts_state === "owed" && (
          <Alert
            type="warning"
            showIcon
            className="production-owed"
            message={t("production.owed.text")}
            action={
              mayUse && (
                <Button
                  size="small"
                  loading={catchUp.pending}
                  disabled={!base.parts.some(({ there }) => there !== "0")}
                  onClick={() => void catchUp.run()}
                >
                  {t("production.catchUp")}
                </Button>
              )
            }
          />
        )}
        <Space size={[24, 4]} wrap className="production-links">
          <span>
            {t("production.product")}:{" "}
            {can("items:read") ? (
              <Link to={path(`/items/${base.item_id}`)}>
                {base.item_code} {base.item_name}
              </Link>
            ) : (
              `${base.item_code} ${base.item_name}`
            )}
          </span>
          {base.bom_id && (
            <span>
              {t("log.kind.bom")}:{" "}
              {can("boms:read") ? (
                <Link to={path(`/boms/${base.bom_id}`)}>{base.bom_code}</Link>
              ) : (
                base.bom_code
              )}{" "}
              ({t("quotation.version", { n: base.bom_revision ?? "" })})
            </span>
          )}
          <span>
            {t("lot")}:{" "}
            {can("stock:read") ? (
              <Link to={path(`/lots/${base.lot_id}`)}>{base.lot_code}</Link>
            ) : (
              base.lot_code
            )}
          </span>
          {base.parent && (
            <span>
              {t("production.parent")}: {related(base.parent)}
            </span>
          )}
          {base.children.length > 0 && (
            <Space size={8} wrap>
              {t("production.children")}: {base.children.map(related)}
            </Space>
          )}
          {base.started_at && (
            <span>{t("production.startedAt", { day: day(base.started_at) })}</span>
          )}
          {base.finished_at && (
            <span>{t("production.finishedAt", { day: day(base.finished_at) })}</span>
          )}
        </Space>
        {editable ? (
          <div className="record-form__columns">
            <div>
              <DecimalField
                name="quantity"
                label={t("production.quantity")}
                unit={base.unit_name}
                required="positive"
                extra={status === "in_progress" ? t("production.quantity.started") : undefined}
              />
              <Form.Item
                name="due_on"
                label={t("production.dueOn")}
                validateTrigger="onSubmit"
                rules={[{ required: true, message: t("required") }]}
              >
                <Input type="date" min="2000-01-01" max="2999-12-31" />
              </Form.Item>
              <Form.Item name="starts_on" label={t("production.startsOn")}>
                <Input type="date" min="2000-01-01" max="2999-12-31" />
              </Form.Item>
            </div>
            <div>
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
              <Form.Item name="notes" label={t("production.notes")}>
                <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
              </Form.Item>
            </div>
          </div>
        ) : (
          <ReadOnly order={base} />
        )}
      </RecordPage>
      <Costs order={base} />
      <ProductionParts
        order={base}
        editable={editable}
        unsaved={changed}
        onAct={onParts}
        onChange={() => open("parts")}
        onLot={(body) =>
          move(() =>
            call(
              api.POST("/api/v1/manufacturing-orders/{order_id}/book-lot", {
                params: params(base),
                body,
              }),
            ),
          )
        }
      />
      <Operations order={base} />
      {dialog === "finish" && (
        <FinishDialog
          order={base}
          onClose={close}
          onFinish={(body) =>
            move(() =>
              call(
                api.POST("/api/v1/manufacturing-orders/{order_id}/finish", {
                  params: params(base),
                  body,
                }),
              ),
            )
          }
        />
      )}
      {dialog === "parts" && (
        <PartsDialog
          order={base}
          onClose={close}
          onSave={(parts) =>
            move(() =>
              call(
                api.PATCH("/api/v1/manufacturing-orders/{order_id}", {
                  params: params(base),
                  body: { parts },
                }),
              ),
            )
          }
        />
      )}
      {dialog === "undo" && (
        <ConfirmDialog
          title={t("production.undo.title", { name: base.code })}
          action={t("production.undo")}
          onConfirm={() => act("undo-finish")}
          onClose={close}
        >
          {t("production.undo.text")}
        </ConfirmDialog>
      )}
      {dialog === "cancel" && (
        <ConfirmDialog
          title={t("order.cancel.title", { name: base.code })}
          action={t("order.cancel")}
          danger
          onConfirm={() => act("cancel")}
          onClose={close}
        >
          {t("production.cancel.text")}
        </ConfirmDialog>
      )}
      {/* so that the form keeps its instance while nothing of it is shown */}
      {!editable && <Form form={form} component={false} />}
    </>
  );
}

function ReadOnly({ order }: { order: Production }) {
  const t = useT();
  const decimal = useDecimal();
  const items = [
    [t("production.quantity"), `${decimal(order.quantity)} ${order.unit_name}`],
    [
      t("production.made"),
      order.made_quantity && `${decimal(order.made_quantity)} ${order.unit_name}`,
    ],
    [t("production.startsOn"), order.starts_on],
    [t("production.dueOn"), order.due_on],
    [t("customer.manager"), order.manager_name],
    [t("production.notes"), order.notes],
  ] as const;
  return (
    <Descriptions
      column={{ xs: 1, md: 2 }}
      items={items.map(([label, value]) => ({ key: label, label, children: value || "–" }))}
    />
  );
}

function Costs({ order }: { order: Production }) {
  const t = useT();
  const decimal = useDecimal();
  const { costs } = order;
  if (!costs || order.status === "canceled") return null;
  return (
    <p className="production-costs">
      {t(order.status === "done" ? "production.cost" : "production.cost.planned")}:{" "}
      <strong>{decimal(costs.total, 2)} THB</strong> (
      {t("production.costs.of", {
        materials: decimal(costs.materials, 2),
        operations: decimal(costs.operations, 2),
      })}
      ), {t("production.perPiece", { cost: decimal(costs.per_piece, 2) })}
    </p>
  );
}

function Operations({ order }: { order: Production }) {
  const t = useT();
  const { can } = useCompany();
  const decimal = useDecimal();
  if (order.operations.length === 0) return null;
  return (
    <section className="stock-section" aria-label={t("production.operations")}>
      <Typography.Title level={2}>{t("production.operations")}</Typography.Title>
      <Table<Production["operations"][number]>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={order.operations}
        columns={[
          { title: t("center"), dataIndex: "work_center_name" },
          { title: t("production.operation"), dataIndex: "description" },
          {
            title: t("production.time"),
            align: "right",
            render: (_, one) => t("production.minutes.short", { n: decimal(one.minutes) }),
          },
          ...(can("costs:read")
            ? [
                {
                  title: `${t("production.cost")} (THB)`,
                  align: "right" as const,
                  render: (_: unknown, one: Production["operations"][number]) =>
                    decimal(one.cost ?? "0", 2),
                },
              ]
            : []),
        ]}
      />
    </section>
  );
}
