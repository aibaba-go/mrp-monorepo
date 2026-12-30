import { call } from "@mrp/api-client";
import {
  DecimalField,
  ErrorAlert,
  FormDialog,
  QueryView,
  StatusTag,
  useDay,
  useDecimal,
  useDialog,
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Form, Select, Space, Table, Typography } from "antd";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { LINE_GOODS, type Order, type OrderLine } from "./orderFields";

const TONES = { not_booked: "neutral", missing: "warning", ready: "success" } as const;
const open_ = ({ quantity, booked }: OrderLine) => Number(quantity) - Number(booked);

/** The goods that are kept for a confirmed order, and what is missing (FR-SAL-04, 13). */
export function OrderGoods(props: { order: Order; onChanged: (order: Order) => void }) {
  const { order, onChanged } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const queryClient = useQueryClient();
  const { dialog, open, close } = useDialog<OrderLine>();
  const mayBook = can("customer_orders:update") || can("stock:update");
  const params = { path: { order_id: order.id } };
  const done = (changed: Order) => {
    void queryClient.invalidateQueries({ queryKey: key("stock") });
    onChanged(changed);
  };
  const book = useSubmit(async (line_id: string | null) =>
    done(
      await call(
        api.POST("/api/v1/customer-orders/{order_id}/book", { params, body: { line_id } }),
      ),
    ),
  );
  const release = useSubmit(async (body: { line_id?: string; booking_id?: string }) =>
    done(await call(api.POST("/api/v1/customer-orders/{order_id}/release", { params, body }))),
  );
  const busy = book.pending || release.pending;
  const lines = order.lines.filter(({ goods }) => goods != null);
  if (lines.length === 0) return null;
  const has = (line: OrderLine) => line.bookings.length > 0 || line.missing !== "0";
  return (
    <section className="interactions" aria-label={t("order.goods")}>
      <div className="interactions__header">
        <Typography.Title level={2}>{t("order.goods")}</Typography.Title>
        {mayBook && (
          <Space wrap>
            {lines.some(has) && (
              <Button disabled={busy} onClick={() => void release.run({})}>
                {t("order.releaseAll")}
              </Button>
            )}
            {order.status !== "ready" && (
              <Button
                type="primary"
                loading={book.pending}
                disabled={busy}
                onClick={() => void book.run(null)}
              >
                {t("order.book")}
              </Button>
            )}
          </Space>
        )}
      </div>
      <ErrorAlert error={book.error ?? release.error} />
      <Table<OrderLine>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={lines}
        columns={[
          { title: t("log.kind.item"), render: (_, line) => `${line.item_code} ${line.item_name}` },
          {
            title: t("order.ordered"),
            align: "right",
            render: (_, line) => `${decimal(line.quantity)} ${line.unit_name}`,
          },
          {
            title: t("stock.booked"),
            render: (_, line) =>
              line.bookings.length === 0
                ? "–"
                : line.bookings.map((one) => (
                    <div key={one.id}>
                      {decimal(one.quantity)} {t("order.booked.from")}{" "}
                      {can("stock:read") ? (
                        <Link to={path(`/lots/${one.lot_id}`)}>{one.lot_code}</Link>
                      ) : (
                        one.lot_code
                      )}{" "}
                      ({one.location_code})
                      {mayBook && (
                        <Button
                          type="text"
                          size="small"
                          disabled={busy}
                          aria-label={t("order.release.one", { lot: one.lot_code })}
                          title={t("order.release.one", { lot: one.lot_code })}
                          onClick={() => void release.run({ booking_id: one.id })}
                        >
                          ×
                        </Button>
                      )}
                    </div>
                  )),
          },
          {
            title: t("stock.missing"),
            align: "right",
            render: (_, line) => (line.missing === "0" ? "–" : decimal(line.missing)),
          },
          {
            title: t("customer.status"),
            render: (_, { goods }) => (
              <StatusTag tone={TONES[goods!]}>{t(LINE_GOODS[goods!])}</StatusTag>
            ),
          },
          ...(mayBook
            ? [
                {
                  title: t("actions"),
                  render: (_: unknown, line: OrderLine) => (
                    <Space wrap size={4}>
                      {open_(line) > 0 && can("stock:read") && (
                        <Button
                          size="small"
                          aria-label={`${t("order.chooseLot")}: ${line.item_name}`}
                          onClick={() => open(line)}
                        >
                          {t("order.chooseLot")}
                        </Button>
                      )}
                      {has(line) && (
                        <Button
                          size="small"
                          disabled={busy}
                          aria-label={`${t("order.release")}: ${line.item_name}`}
                          onClick={() => void release.run({ line_id: line.id })}
                        >
                          {t("order.release")}
                        </Button>
                      )}
                    </Space>
                  ),
                },
              ]
            : []),
        ]}
      />
      {dialog && <LotDialog orderId={order.id} line={dialog} onBooked={done} onClose={close} />}
    </section>
  );
}

function LotDialog(props: {
  orderId: string;
  line: OrderLine;
  onBooked: (order: Order) => void;
  onClose: () => void;
}) {
  const { orderId, line, onBooked, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const submissionKey = useSubmissionKey();
  const lots = useQuery({
    queryKey: key("stock", "lots", "free", line.item_id!),
    queryFn: async () => {
      const query = { item_id: line.item_id!, page_size: 200, sort: "received_at" };
      const { items } = await call(api.GET("/api/v1/lots", { params: { query } }));
      return items.filter(({ free }) => free !== "0");
    },
  });
  return (
    <QueryView query={lots}>
      {(found) => (
        <FormDialog<{ lot_id: string; quantity: string }>
          title={t("order.chooseLot.title", { name: line.item_name ?? "" })}
          action={t("order.chooseLot.save")}
          submit={async ({ lot_id, quantity }) => {
            const body = { line_id: line.id, lot_id, quantity: quantity.trim() };
            const params = {
              path: { order_id: orderId },
              header: { "idempotency-key": submissionKey(body) },
            };
            const order = await call(
              api.POST("/api/v1/customer-orders/{order_id}/bookings", { params, body }),
            );
            onClose();
            onBooked(order);
          }}
          onClose={onClose}
        >
          <LotFields line={line} lots={found} />
        </FormDialog>
      )}
    </QueryView>
  );
}

function LotFields(props: {
  line: OrderLine;
  lots: { id: string; code: string; location_code: string; free: string; received_at: string }[];
}) {
  const { line, lots } = props;
  const t = useT();
  const decimal = useDecimal();
  const day = useDay();
  const form = Form.useFormInstance<{ quantity: string }>();
  if (lots.length === 0)
    return <Typography.Paragraph>{t("order.chooseLot.none")}</Typography.Paragraph>;
  const wanted = open_(line);
  return (
    <>
      <Form.Item
        name="lot_id"
        label={t("lot")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Select
          showSearch
          optionFilterProp="label"
          // as much as fits, which can still be changed
          onChange={(id: string) => {
            const free = lots.find((one) => one.id === id)!.free;
            const most = Number(free) < wanted ? free : String(Number(wanted.toFixed(4)));
            form.setFieldValue("quantity", most);
          }}
          options={lots.map((one) => ({
            value: one.id,
            label: t("order.lot", {
              ...{ lot: one.code, place: one.location_code, day: day(one.received_at) },
              quantity: `${decimal(one.free)} ${line.unit_name}`,
            }),
          }))}
        />
      </Form.Item>
      <DecimalField
        name="quantity"
        label={t("stock.quantity")}
        unit={line.unit_name}
        required="positive"
      />
    </>
  );
}
