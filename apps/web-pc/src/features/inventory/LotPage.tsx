import { call, type components } from "@mrp/api-client";
import {
  ConfirmDialog,
  DecimalField,
  ErrorAlert,
  Loading,
  PageHeader,
  QueryView,
  StatusTag,
  useDay,
  useDecimal,
  useDialog,
  useSend,
  useSubmit,
} from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Descriptions, Form, Input, Space, Table, Typography } from "antd";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { RecordDialog } from "../../components/RecordDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { MoveDialog, WriteOffDialog } from "./dialogs";
import {
  CURRENCY,
  LOT_SOURCES,
  LOT_STATES,
  ORDER_PAGES,
  STOCK,
  type Lot,
  type LotBooking,
} from "./fields";
import "./inventory.css";
import { MoveList } from "./MoveList";

/** PG-INV-02 */
export function LotPage() {
  const { lotId = "" } = useParams();
  return <OneLot key={lotId} id={lotId} />;
}

function OneLot({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key(STOCK, "lot", id),
    queryFn: () => call(api.GET("/api/v1/lots/{lot_id}", { params: { path: { lot_id: id } } })),
  });
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(lot) => <LotDetails lot={lot} />}</QueryView>;
}

function LotDetails({ lot }: { lot: Lot }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const day = useDay();
  const navigate = useNavigate();
  const send = useSend(key(STOCK));
  const { dialog, open, close } = useDialog<"move" | "off" | "correct" | "cancel">();
  // Goes there after the dialog is gone: while it is open, leaving the page would be asked about.
  const [movedTo, setMovedTo] = useState<string>();
  useEffect(() => {
    if (movedTo && movedTo !== lot.id) void navigate(path(`/lots/${movedTo}`));
  }, [movedTo]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each move
  const isThere = lot.status === "received";
  const amount = (quantity: string) => `${decimal(quantity)} ${lot.unit_name}`;
  const fields = [
    [
      t("log.kind.item"),
      <Link key="item" to={path(`/items/${lot.item_id}`)}>
        {lot.item_code} {lot.item_name}
      </Link>,
    ],
    ...(lot.expected_quantity != null
      ? [
          [t("stock.expected"), amount(lot.expected_quantity)],
          [t("purchase.expectedOn"), lot.expected_on],
        ]
      : [[t("location"), lot.location_code]]),
    [t("lot.remaining"), amount(lot.remaining)],
    [t("lot.free"), amount(lot.free)],
    [t("lot.quantity"), amount(lot.quantity)],
    ...(lot.unit_cost != null && lot.value != null
      ? [
          [t("lot.cost"), `${decimal(lot.unit_cost, 2)} ${CURRENCY}`],
          [t("stock.value"), `${decimal(lot.value, 2)} ${CURRENCY}`],
        ]
      : []),
    [t("lot.source"), t(LOT_SOURCES[lot.source])],
    ...(isThere ? [[t("lot.received"), day(lot.received_at)]] : []),
    ...(lot.split_from_id
      ? [
          [
            t("lot.splitFrom"),
            <Link key="from" to={path(`/lots/${lot.split_from_id}`)}>
              {lot.split_from_code}
            </Link>,
          ],
        ]
      : []),
    ...(lot.notes ? [[t("item.notes"), lot.notes]] : []),
  ] as const;
  return (
    <>
      <PageHeader
        title={`${lot.code} ${lot.item_name}`}
        tag={
          lot.status !== "received" && (
            <StatusTag tone="neutral">{t(LOT_STATES[lot.status])}</StatusTag>
          )
        }
        actions={
          isThere && (
            <Space wrap>
              {can("stock:update") && lot.remaining !== "0" && (
                <>
                  <Button onClick={() => open("move")}>{t("lot.move")}</Button>
                  <Button onClick={() => open("off")}>{t("off.new")}</Button>
                </>
              )}
              {can("stock:update") && (
                <Button onClick={() => open("correct")}>{t("lot.correct")}</Button>
              )}
              {can("stock:delete") &&
                !lot.split_from_id &&
                lot.source !== "purchase" &&
                lot.free === lot.quantity && (
                  <Button danger onClick={() => open("cancel")}>
                    {t("lot.cancel")}
                  </Button>
                )}
            </Space>
          )
        }
      />
      <Descriptions
        column={{ xs: 1, md: 2 }}
        items={fields.map(([label, children], n) => ({ key: n, label, children }))}
      />
      {lot.booked !== "0" && <BookingsOfLot lot={lot} />}
      <section className="stock-section" aria-label={t("moves")}>
        <Typography.Title level={2}>{t("moves")}</Typography.Title>
        <MoveList lotId={lot.id} />
      </section>
      {dialog === "move" && (
        <MoveDialog lot={lot} onMoved={({ id }) => setMovedTo(id)} onClose={close} />
      )}
      {dialog === "off" && <WriteOffDialog lot={lot} onClose={close} />}
      {dialog === "correct" && <CorrectDialog lot={lot} onClose={close} />}
      {dialog === "cancel" && (
        <ConfirmDialog
          title={t("lot.cancel.title", { name: lot.code })}
          action={t("lot.cancel")}
          danger
          onConfirm={async () => {
            const params = {
              path: { lot_id: lot.id },
              header: { "if-match": `"${lot.version}"` },
            };
            await send(api.POST("/api/v1/lots/{lot_id}/cancel", { params }));
            close();
          }}
          onClose={close}
        >
          {t("lot.cancel.text")}
        </ConfirmDialog>
      )}
    </>
  );
}

/** For whom its goods are kept. */
function BookingsOfLot({ lot }: { lot: Lot }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const send = useSend(key(STOCK));
  const release = useSubmit((order_id: string, booking_id: string) => {
    const params = { path: { order_id } };
    return send(
      api.POST("/api/v1/customer-orders/{order_id}/release", { params, body: { booking_id } }),
    );
  });
  const query = useQuery({
    queryKey: key(STOCK, "lot", lot.id, "bookings"),
    queryFn: () =>
      call(api.GET("/api/v1/lots/{lot_id}/bookings", { params: { path: { lot_id: lot.id } } })),
  });
  const orders = can("customer_orders:read");
  return (
    <section className="stock-section" aria-label={t("stock.booked")}>
      <Typography.Title level={2}>{t("stock.booked")}</Typography.Title>
      <ErrorAlert error={release.error} />
      <QueryView query={query}>
        {(bookings) => (
          <Table
            rowKey="id"
            size="small"
            pagination={false}
            dataSource={bookings}
            columns={[
              {
                title: t("order"),
                render: (_, { order_kind, order_id, order_code }) => {
                  const { page, needs } = ORDER_PAGES[order_kind];
                  if (!can(needs)) return order_code;
                  return <Link to={path(`/${page}/${order_id}`)}>{order_code}</Link>;
                },
              },
              {
                title: t("stock.quantity"),
                align: "right",
                render: (_, one) => `${decimal(one.quantity)} ${lot.unit_name}`,
              },
              { title: t("order.deliverOn"), render: (_, one) => one.needed_on ?? "–" },
              ...(orders && (can("stock:update") || can("customer_orders:update"))
                ? [
                    {
                      title: t("actions"),
                      // parts of a manufacturing order are released there
                      render: (_: unknown, one: LotBooking) =>
                        one.order_kind === "customer_order" && (
                          <Button
                            size="small"
                            disabled={release.pending}
                            aria-label={`${t("order.release")}: ${one.order_code}`}
                            onClick={() => void release.run(one.order_id, one.id)}
                          >
                            {t("order.release")}
                          </Button>
                        ),
                    },
                  ]
                : []),
            ]}
          />
        )}
      </QueryView>
    </section>
  );
}

interface Values {
  unit_cost?: string;
  notes: string;
}

function CorrectDialog({ lot, onClose }: { lot: Lot; onClose: () => void }) {
  const t = useT();
  const { api, can, key } = useCompany();
  const decimal = useDecimal();
  const send = useSend(key(STOCK));
  const path = { lot_id: lot.id };
  const costs = can("costs:read") && can("costs:update");
  return (
    <RecordDialog<Lot, Values>
      title={t("lot.correct.title", { name: lot.code })}
      action={t("lot.correct.save")}
      record={lot}
      valuesOf={({ unit_cost, notes }) => ({
        ...(costs && { unit_cost: unit_cost ?? "0" }),
        notes: notes ?? "",
      })}
      clean={({ unit_cost, notes }) => ({
        ...(unit_cost !== undefined && { unit_cost: unit_cost.trim() }),
        notes: notes.trim(),
      })}
      create={() => Promise.resolve()} // it is there already
      change={({ version }, changes) => {
        const params = { path, header: { "if-match": `"${version}"` } };
        const body = {
          ...changes,
          ...(changes.notes === "" && { notes: null }),
        } as components["schemas"]["LotChange"];
        return send(api.PATCH("/api/v1/lots/{lot_id}", { params, body }));
      }}
      read={async () => [await call(api.GET("/api/v1/lots/{lot_id}", { params: { path } }))]}
      fields={{
        unit_cost: { label: t("lot.cost"), show: (cost) => (cost ? decimal(cost, 2) : "–") },
        notes: { label: t("item.notes"), show: (notes) => notes || "–" },
      }}
      onClose={onClose}
    >
      {costs && (
        <DecimalField
          name="unit_cost"
          label={t("lot.cost")}
          extra={t("lot.correct.hint")}
          unit={`${CURRENCY} / ${lot.unit_name}`}
          decimals={6}
          required
        />
      )}
      <Form.Item name="notes" label={t("item.notes")}>
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
      </Form.Item>
    </RecordDialog>
  );
}
