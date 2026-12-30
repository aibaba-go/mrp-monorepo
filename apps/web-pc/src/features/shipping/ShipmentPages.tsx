import { call } from "@mrp/api-client";
import {
  DataList,
  ErrorAlert,
  known,
  ListFilters,
  Loading,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useDay,
  useListState,
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Input, Select, Table, Tabs, Typography } from "antd";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  SHIPMENT_STATUSES,
  SHIPMENT_TONES,
  type Ready,
  type Shipment,
  type ShipmentInList,
  type ShippableLine,
} from "./fields";
import { chosenOf, LinePicker, linesOf, type Picked } from "./LinePicker";
import { ShipmentEditor } from "./ShipmentEditor";
import "./shipping.css";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "ship_on"];
const FILTERS = ["q", "status", "list"] as const;

export function ShipmentStatusTag({ status }: Pick<ShipmentInList, "status">) {
  const t = useT();
  return <StatusTag tone={SHIPMENT_TONES[status]}>{t(SHIPMENT_STATUSES[status])}</StatusTag>;
}

/** PG-SHP-01: shipments, and the orders that could be shipped (FR-SHP-02, 11). */
export function ShipmentsPage() {
  const t = useT();
  const day = useDay();
  const { api, key, path } = useCompany();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const query = {
    ...{ page: state.page, q: filters.q, status: known(SHIPMENT_STATUSES, filters.status) },
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
  };
  const shipments = useQuery({
    queryKey: key("shipments", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/shipments", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const ready = useQuery({
    queryKey: key("shipments", "ready"),
    queryFn: () => call(api.GET("/api/v1/shipments/ready")),
  });
  const list = (
    <>
      <ListFilters state={state}>
        <SearchField
          label={t("shipments.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(SHIPMENT_STATUSES).map(([value, text]) => ({
            value,
            label: t(text),
          }))}
        />
      </ListFilters>
      <DataList<ShipmentInList>
        query={shipments}
        state={state}
        empty={t("shipments.empty")}
        columns={[
          {
            key: "code",
            title: t("vendor.code"),
            sorter: true,
            render: (_, one) => <Link to={path(`/shipments/${one.id}`)}>{one.code}</Link>,
          },
          { title: t("order"), dataIndex: "order_code" },
          { title: t("customer"), dataIndex: "customer_name" },
          { title: t("customer.status"), render: (_, one) => <ShipmentStatusTag {...one} /> },
          {
            key: "ship_on",
            title: t("shipment.shipOn"),
            sorter: true,
            render: (_, one) => one.ship_on ?? "–",
          },
          {
            title: t("shipment.shippedAt"),
            render: (_, one) => (one.shipped_at ? day(one.shipped_at) : "–"),
          },
          { title: t("shipment.deliveredOn"), render: (_, one) => one.delivered_on ?? "–" },
          { title: t("shipment.tracking"), render: (_, one) => one.tracking_no ?? "–" },
        ]}
      />
    </>
  );
  return (
    <>
      <PageHeader title={t("shipments")} />
      <Tabs
        activeKey={filters.list === "ready" ? "ready" : "all"}
        onChange={(one) => filter({ list: one === "ready" ? one : undefined })}
        items={[
          { key: "all", label: t("shipments"), children: list },
          {
            key: "ready",
            label: `${t("shipments.ready")}${ready.data ? ` (${ready.data.length})` : ""}`,
            children: (
              <QueryView query={ready}>{(orders) => <ReadyOrders orders={orders} />}</QueryView>
            ),
          },
        ]}
      />
    </>
  );
}

function ReadyOrders({ orders }: { orders: Ready[] }) {
  const t = useT();
  const { can, path } = useCompany();
  const navigate = useNavigate();
  return (
    <Table<Ready>
      rowKey="order_id"
      dataSource={orders}
      scroll={{ x: true }}
      pagination={{ pageSize: 50, hideOnSinglePage: true, showSizeChanger: false }}
      locale={{ emptyText: t("shipments.ready.empty") }}
      columns={[
        {
          title: t("order"),
          render: (_, one) =>
            can("customer_orders:read") ? (
              <Link to={path(`/customer-orders/${one.order_id}`)}>{one.order_code}</Link>
            ) : (
              one.order_code
            ),
        },
        { title: t("customer"), dataIndex: "customer_name" },
        { title: t("order.reference"), render: (_, one) => one.customer_reference ?? "–" },
        { title: t("order.deliverOn"), render: (_, one) => one.deliver_on ?? "–" },
        {
          title: t("order.goods"),
          render: (_, one) => (
            <StatusTag tone={one.is_complete ? "success" : "neutral"}>
              {t(one.is_complete ? "shipments.ready.all" : "shipments.ready.some")}
            </StatusTag>
          ),
        },
        ...(can("shipments:create")
          ? [
              {
                title: t("actions"),
                render: (_: unknown, one: Ready) => (
                  <Button
                    size="small"
                    aria-label={`${t("shipment.new")}: ${one.order_code}`}
                    onClick={() => void navigate(path(`/shipments/new?order=${one.order_id}`))}
                  >
                    {t("shipment.new")}
                  </Button>
                ),
              },
            ]
          : []),
      ]}
    />
  );
}

/** What can leave of the order in the address, all of it chosen (FR-SHP-01). */
export function NewShipmentPage() {
  const t = useT();
  const { api, key } = useCompany();
  const [asked] = useSearchParams();
  const order_id = asked.get("order") ?? "";
  const query = useQuery({
    queryKey: key("shipments", "shippable", order_id),
    queryFn: () =>
      call(api.GET("/api/v1/shipments/shippable", { params: { query: { order_id } } })),
    enabled: UUID.test(order_id),
  });
  if (!UUID.test(order_id)) return <Alert type="info" showIcon message={t("shipment.noOrder")} />;
  // What an earlier page has read may be in another shipment now.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(found) => <NewShipment order={found} />}</QueryView>;
}

function NewShipment(props: {
  order: {
    order_id: string;
    order_code: string;
    customer_name: string;
    shipping_address: string | null;
    lines: ShippableLine[];
  };
}) {
  const { order } = props;
  const t = useT();
  const { api, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const [picked, setPicked] = useState<Picked>(() => chosenOf(order.lines));
  const [shipOn, setShipOn] = useState("");
  const [incomplete, setIncomplete] = useState(false);
  const [made, setMade] = useState<string>();
  useEffect(() => {
    if (made) void navigate(path(`/shipments/${made}`), { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  const save = useSubmit(async () => {
    const lines = linesOf(order.lines, picked);
    setIncomplete(!lines);
    if (!lines) return;
    const body = { order_id: order.order_id, ship_on: shipOn || null, lines };
    const params = { header: { "idempotency-key": submissionKey(body) } };
    const shipment = await call(api.POST("/api/v1/shipments", { params, body }));
    void queryClient.invalidateQueries({ queryKey: key("shipments") });
    setMade(shipment.id);
  });
  return (
    <>
      <PageHeader title={`${t("shipment.new")}: ${order.order_code} ${order.customer_name}`} />
      <ErrorAlert error={save.error} />
      {incomplete && (
        <Alert type="error" showIcon role="alert" message={t("shipment.incomplete")} />
      )}
      {order.shipping_address && (
        <p className="shipment-address">
          <strong>{t("order.shippingAddress")}:</strong> {order.shipping_address}
        </p>
      )}
      <LinePicker lines={order.lines} picked={picked} onChange={setPicked} />
      <div className="shipment-create">
        <label htmlFor="ship-on">{t("shipment.shipOn")}</label>
        <Input
          id="ship-on"
          type="date"
          min="2000-01-01"
          max="2999-12-31"
          value={shipOn}
          onChange={(event) => setShipOn(event.target.value)}
        />
        <Button
          type="primary"
          loading={save.pending}
          disabled={order.lines.length === 0}
          onClick={() => void save.run()}
        >
          {t("shipment.create")}
        </Button>
      </div>
    </>
  );
}

/** PG-SHP-02 */
export function ShipmentPage() {
  const { shipmentId = "" } = useParams();
  return <OneShipment key={shipmentId} id={shipmentId} />;
}

function OneShipment({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("shipments", "one", id),
    queryFn: async (): Promise<Shipment> => ({
      ...(await call(
        api.GET("/api/v1/shipments/{shipment_id}", { params: { path: { shipment_id: id } } }),
      )),
      deleted: false,
    }),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(one) => <ShipmentEditor shipment={one} />}</QueryView>;
}

/** On the page of an order. */
export function ShipmentsOfOrder(props: {
  order: { id: string; status: string };
  unsaved: boolean;
}) {
  const { order, unsaved } = props;
  const t = useT();
  const day = useDay();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const query = { order_id: order.id, page_size: 50 };
  const shipments = useQuery({
    queryKey: key("shipments", "list", "of", order.id),
    queryFn: () => call(api.GET("/api/v1/shipments", { params: { query } })),
    enabled: can("shipments:read"),
  });
  if (!can("shipments:read")) return null;
  const open = ["confirmed", "preparing", "ready"].includes(order.status);
  return (
    <section className="stock-section" aria-label={t("shipments")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("shipments")}</Typography.Title>
        {open && can("shipments:create") && (
          <Button
            disabled={unsaved}
            title={unsaved ? t("quotation.saveFirst") : undefined}
            onClick={() => void navigate(path(`/shipments/new?order=${order.id}`))}
          >
            {t("shipment.new")}
          </Button>
        )}
      </div>
      <QueryView query={shipments}>
        {({ items }) => (
          <Table<ShipmentInList>
            rowKey="id"
            size="small"
            pagination={false}
            scroll={{ x: "max-content" }}
            dataSource={items}
            locale={{ emptyText: t("shipments.empty") }}
            columns={[
              {
                title: t("vendor.code"),
                render: (_, one) => <Link to={path(`/shipments/${one.id}`)}>{one.code}</Link>,
              },
              { title: t("customer.status"), render: (_, one) => <ShipmentStatusTag {...one} /> },
              {
                title: t("shipment.shippedAt"),
                render: (_, one) => (one.shipped_at ? day(one.shipped_at) : "–"),
              },
              { title: t("shipment.deliveredOn"), render: (_, one) => one.delivered_on ?? "–" },
            ]}
          />
        )}
      </QueryView>
    </section>
  );
}
