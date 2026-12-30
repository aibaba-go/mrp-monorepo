import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  dayFromToday,
  ErrorAlert,
  FormDialog,
  QueryView,
  StatusTag,
  useDay,
  useDecimal,
  useDialog,
  useSubmit,
} from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Form, Input, Modal, Space, Table, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { PdfButton } from "../../components/PdfButton";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { NewFeedback } from "../feedback";
import {
  cleanShipment,
  SHIPMENT_FIELDS,
  shipmentValues,
  type Shipment,
  type ShipmentLine,
  type ShipmentValues,
  type ShippableLine,
} from "./fields";
import { LinePicker, linesOf, pickedOf, type Picked } from "./LinePicker";
import { ShipmentStatusTag } from "./ShipmentPages";
import "./shipping.css";

const params = ({ id, version }: EditedRecord) => ({
  path: { shipment_id: id },
  header: { "if-match": `"${version}"` },
});
type Answer = Omit<Shipment, "deleted">;
const whole = (shipment: Answer): Shipment => ({ ...shipment, deleted: false });

type Dialog = "ship" | "undo" | "cancel" | "lines" | "delivery" | "feedback";

/** PG-SHP-02: a shipment (FR-SHP-02, 04, 05, 12). */
export function ShipmentEditor(props: { shipment: Shipment }) {
  const t = useT();
  const { api, can, path } = useCompany();
  const day = useDay();
  const { dialog, open, close } = useDialog<Dialog>();
  const editor = useRecordEditor<Shipment, ShipmentValues>({
    record: props.shipment,
    initial: () => shipmentValues(props.shipment),
    valuesOf: shipmentValues,
    clean: cleanShipment,
    locked: ({ status }) => status === "canceled",
    list: "shipments",
    dependents: ["stock", "customer-orders", "shipments"],
    saved: t("shipment.saved"),
    requests: {
      read: async (id) =>
        whole(
          await call(
            api.GET("/api/v1/shipments/{shipment_id}", { params: { path: { shipment_id: id } } }),
          ),
        ),
      create: () => Promise.reject(new Error("a shipment begins on another page")),
      change: async (one, body) =>
        whole(
          await call(api.PATCH("/api/v1/shipments/{shipment_id}", { params: params(one), body })),
        ),
      remove: () => Promise.reject(new Error("a shipment is canceled instead")),
      restore: () => Promise.reject(new Error("a shipment is canceled instead")),
    },
  });
  const { changed, editable } = editor;
  const base = editor.base!;
  const { status } = base;
  const isNew = status === "new";

  const move = async (change: () => Promise<Answer>) => {
    await editor.orConflict({}, async () => editor.show(whole(await change())));
    close(); // also after a conflict, which has a dialog of its own
  };
  const act = (action: "undo" | "cancel") =>
    move(() =>
      call(api.POST(`/api/v1/shipments/{shipment_id}/${action}`, { params: params(base) })),
    );
  const sign = (body: { delivered_on: string | null; received_by?: string; note?: string }) =>
    move(() =>
      call(
        api.POST("/api/v1/shipments/{shipment_id}/delivery", {
          params: params(base),
          body: {
            delivered_on: body.delivered_on,
            received_by: body.received_by?.trim() || null,
            note: body.note?.trim() || null,
          },
        }),
      ),
    );
  const unsign = useSubmit(() => sign({ delivered_on: null }));
  const saveFirst = { disabled: changed, title: changed ? t("quotation.saveFirst") : undefined };
  const words = (value: unknown) => (value == null || value === "" ? "–" : String(value));
  return (
    <>
      <RecordPage
        editor={editor}
        texts="shipment"
        nameOf={({ customer_name }) => customer_name}
        mayDelete={false}
        tag={<ShipmentStatusTag status={status} />}
        actions={
          <>
            <PdfButton
              unsaved={changed}
              request={() =>
                api.GET("/api/v1/shipments/{shipment_id}/document", {
                  params: { path: { shipment_id: base.id } },
                  parseAs: "blob",
                })
              }
            />
            {editable && isNew && can("stock:update") && (
              <Button type="primary" {...saveFirst} onClick={() => open("ship")}>
                {t("shipment.ship")}
              </Button>
            )}
            {editable && status === "shipped" && (
              <Button type="primary" {...saveFirst} onClick={() => open("delivery")}>
                {t("shipment.sign")}
              </Button>
            )}
            {editable && status === "delivered" && (
              <Button loading={unsign.pending} {...saveFirst} onClick={() => void unsign.run()}>
                {t("shipment.unsign")}
              </Button>
            )}
            {base.shipped_at && can("feedback:create") && (
              <Button {...saveFirst} onClick={() => open("feedback")}>
                {t("feedback.new")}
              </Button>
            )}
            {editable && status === "shipped" && can("stock:delete") && (
              <Button {...saveFirst} onClick={() => open("undo")}>
                {t("shipment.undo")}
              </Button>
            )}
            {isNew && can("shipments:delete") && (
              <Button danger {...saveFirst} onClick={() => open("cancel")}>
                {t("shipment.cancel")}
              </Button>
            )}
          </>
        }
        field={(name, value) => ({
          label: t(SHIPMENT_FIELDS[name as keyof ShipmentValues]),
          text: words(value),
        })}
      >
        <ErrorAlert error={unsign.error} />
        <Space size={[24, 4]} wrap className="shipment-links">
          <span>
            {t("order")}:{" "}
            {can("customer_orders:read") ? (
              <Link to={path(`/customer-orders/${base.order_id}`)}>{base.order_code}</Link>
            ) : (
              base.order_code
            )}
          </span>
          {base.shipped_at && (
            <span>
              {t("shipment.shippedAt")}: {day(base.shipped_at)}
            </span>
          )}
          {base.delivered_on && (
            <span>
              {t("shipment.deliveredOn")}: {base.delivered_on}
              {base.received_by && ` (${base.received_by})`}
            </span>
          )}
        </Space>
        {base.delivery_note && (
          <Alert
            type="info"
            showIcon
            className="shipment-note"
            message={t("shipment.deliveryNote")}
            description={base.delivery_note}
          />
        )}
        <div className="record-form__columns">
          <div>
            <Form.Item name="ship_on" label={t("shipment.shipOn")}>
              <Input type="date" min="2000-01-01" max="2999-12-31" {...(!isNew && LOCKED)} />
            </Form.Item>
            <Form.Item name="tracking_no" label={t("shipment.tracking")}>
              <Input autoComplete="off" maxLength={100} />
            </Form.Item>
            <Form.Item
              name="code"
              label={t("vendor.code")}
              validateTrigger="onSubmit"
              rules={[{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoComplete="off" maxLength={60} {...(!isNew && LOCKED)} />
            </Form.Item>
          </div>
          <div>
            <Form.Item name="address" label={t("order.shippingAddress")}>
              <Input.TextArea
                autoSize={{ minRows: 3, maxRows: 8 }}
                maxLength={5000}
                {...(!isNew && LOCKED)}
              />
            </Form.Item>
            <Form.Item name="notes" label={t("shipment.notes")}>
              <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
            </Form.Item>
          </div>
        </div>
      </RecordPage>
      <Lines
        shipment={base}
        onChange={editable && isNew ? () => open("lines") : undefined}
        unsaved={changed}
      />
      {dialog === "ship" && (
        <FormDialog<{ shipped_on: string }>
          title={t("shipment.ship.title", { name: base.code })}
          action={t("shipment.ship")}
          initialValues={{ shipped_on: dayFromToday() }}
          submit={({ shipped_on }) =>
            move(() =>
              call(
                api.POST("/api/v1/shipments/{shipment_id}/ship", {
                  params: params(base),
                  body: { shipped_on: shipped_on || null },
                }),
              ),
            )
          }
          onClose={close}
        >
          <Typography.Paragraph>{t("shipment.ship.text")}</Typography.Paragraph>
          <Form.Item name="shipped_on" label={t("shipment.shippedAt")}>
            <Input type="date" min="2000-01-01" max={dayFromToday()} />
          </Form.Item>
        </FormDialog>
      )}
      {dialog === "delivery" && (
        <FormDialog<{ delivered_on: string; received_by?: string; note?: string }>
          title={t("shipment.sign.title", { name: base.code })}
          action={t("shipment.sign.save")}
          initialValues={{ delivered_on: dayFromToday() }}
          submit={sign}
          onClose={close}
        >
          <Form.Item
            name="delivered_on"
            label={t("shipment.deliveredOn")}
            validateTrigger="onSubmit"
            rules={[{ required: true, message: t("required") }]}
          >
            <Input type="date" min="2000-01-01" max={dayFromToday()} />
          </Form.Item>
          <Form.Item name="received_by" label={t("shipment.receivedBy")}>
            <Input autoComplete="off" maxLength={100} />
          </Form.Item>
          <Form.Item
            name="note"
            label={t("shipment.deliveryNote")}
            extra={t("shipment.deliveryNote.hint")}
          >
            <Input.TextArea autoSize={{ minRows: 2, maxRows: 8 }} maxLength={5000} />
          </Form.Item>
        </FormDialog>
      )}
      {dialog === "feedback" && (
        <NewFeedback
          orderId={base.order_id}
          shipmentId={base.id}
          text={base.delivery_note}
          onClose={close}
        />
      )}
      {dialog === "undo" && (
        <ConfirmDialog
          title={t("shipment.undo.title", { name: base.code })}
          action={t("shipment.undo")}
          onConfirm={() => act("undo")}
          onClose={close}
        >
          {t("shipment.undo.text")}
        </ConfirmDialog>
      )}
      {dialog === "cancel" && (
        <ConfirmDialog
          title={t("shipment.cancel.title", { name: base.code })}
          action={t("shipment.cancel")}
          danger
          onConfirm={() => act("cancel")}
          onClose={close}
        >
          {t("shipment.cancel.text")}
        </ConfirmDialog>
      )}
      {dialog === "lines" && (
        <LinesDialog
          shipment={base}
          onClose={close}
          onSave={(lines) =>
            move(() =>
              call(
                api.PATCH("/api/v1/shipments/{shipment_id}", {
                  params: params(base),
                  body: { lines },
                }),
              ),
            )
          }
        />
      )}
    </>
  );
}

const LOCKED = { disabled: true };

function Lines(props: { shipment: Shipment; onChange?: () => void; unsaved: boolean }) {
  const { shipment, onChange, unsaved } = props;
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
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
            {t("shipment.changeLines")}
          </Button>
        )}
      </div>
      <Table<ShipmentLine>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={shipment.lines}
        columns={[
          { title: t("location"), render: (_, line) => line.location_code ?? "–" },
          {
            title: t("inquiry.requirement"),
            render: (_, line) =>
              line.item_id && can("items:read") ? (
                <Link to={path(`/items/${line.item_id}`)}>
                  {line.item_code} {line.description}
                </Link>
              ) : (
                line.description
              ),
          },
          {
            title: t("lot"),
            render: (_, line) => (
              <>
                {line.lot_id && can("stock:read") ? (
                  <Link to={path(`/lots/${line.lot_id}`)}>{line.lot_code}</Link>
                ) : (
                  (line.lot_code ?? "–")
                )}{" "}
                {shipment.status === "new" && !line.is_there && (
                  <StatusTag tone="warning">{t("shipment.notThere")}</StatusTag>
                )}
              </>
            ),
          },
          {
            title: t("stock.quantity"),
            align: "right",
            render: (_, line) => `${decimal(line.quantity)} ${line.unit_name}`,
          },
        ]}
      />
    </section>
  );
}

function LinesDialog(props: {
  shipment: Shipment;
  onSave: (lines: NonNullable<ReturnType<typeof linesOf>>) => Promise<unknown>;
  onClose: () => void;
}) {
  const { shipment, onSave, onClose } = props;
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("shipments", "shippable", shipment.order_id, shipment.id),
    queryFn: async () => {
      const asked = { order_id: shipment.order_id, shipment_id: shipment.id };
      return (await call(api.GET("/api/v1/shipments/shippable", { params: { query: asked } })))
        .lines;
    },
    staleTime: 0,
    gcTime: 0,
  });
  return (
    <QueryView query={query}>
      {(lines) => <LinesForm shipment={shipment} lines={lines} onSave={onSave} onClose={onClose} />}
    </QueryView>
  );
}

function LinesForm(props: {
  shipment: Shipment;
  lines: ShippableLine[];
  onSave: (lines: NonNullable<ReturnType<typeof linesOf>>) => Promise<unknown>;
  onClose: () => void;
}) {
  const { shipment, lines, onSave, onClose } = props;
  const t = useT();
  const [picked, setPicked] = useState<Picked>(() => pickedOf(shipment.lines));
  const [incomplete, setIncomplete] = useState(false);
  const save = useSubmit(async () => {
    const chosen = linesOf(lines, picked);
    setIncomplete(!chosen);
    if (chosen) await onSave(chosen);
  });
  return (
    <Modal
      open
      width={900}
      title={t("shipment.changeLines.title", { name: shipment.code })}
      okText={t("shipment.changeLines.save")}
      cancelText={t("cancel")}
      confirmLoading={save.pending}
      onOk={() => void save.run()}
      onCancel={onClose}
    >
      <ErrorAlert error={save.error} />
      {incomplete && (
        <Alert type="error" showIcon role="alert" message={t("shipment.incomplete")} />
      )}
      <LinePicker lines={lines} picked={picked} onChange={setPicked} />
    </Modal>
  );
}
