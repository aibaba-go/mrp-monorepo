import { call } from "@mrp/api-client";
import { ErrorAlert, StatusTag, useDecimal, useDialog, useSubmit } from "@mrp/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Space, Table, Typography } from "antd";
import { Link } from "react-router";

import { LotDialog } from "../../components/LotDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { LINE_GOODS, type Order, type OrderLine } from "./orderFields";

const TONES = {
  not_booked: "neutral",
  missing: "warning",
  delayed: "warning",
  possibly_delayed: "warning",
  expected: "neutral",
  ready: "success",
  shipped: "success",
} as const;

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
            {order.status === "confirmed" && (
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
          ...(lines.some(({ shipped }) => shipped !== "0")
            ? [
                {
                  title: t("order.shipped"),
                  align: "right" as const,
                  render: (_: unknown, line: OrderLine) => decimal(line.shipped),
                },
              ]
            : []),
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
                      (
                      {one.expected_on
                        ? t("lot.expectedOn", { day: one.expected_on })
                        : one.location_code}
                      )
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
                      {line.unbooked !== "0" && can("stock:read") && (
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
      {dialog && (
        <LotDialog
          item={{ id: dialog.item_id!, name: dialog.item_name ?? "", unit: dialog.unit_name }}
          open={dialog.unbooked}
          onChoose={async (lot, submissionKey) => {
            const body = { line_id: dialog.id, ...lot };
            const header = { "idempotency-key": submissionKey(body) };
            const booked = await call(
              api.POST("/api/v1/customer-orders/{order_id}/bookings", {
                params: { ...params, header },
                body,
              }),
            );
            close();
            done(booked);
          }}
          onClose={close}
        />
      )}
    </section>
  );
}
