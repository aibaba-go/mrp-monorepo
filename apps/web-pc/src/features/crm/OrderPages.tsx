import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  DataList,
  ErrorAlert,
  FormDialog,
  known,
  ListFilters,
  Loading,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useDecimal,
  useDialog,
  useListState,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space, Table, Typography, type TableProps } from "antd";
import { Link, useParams } from "react-router";

import { RecordField, RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { OrderStatusTag } from "./OrderContent";
import { OrderEditor } from "./OrderEditor";
import { ORDER_STATUSES, type OrderInList } from "./orderFields";
import { readCustomer, useFindCustomers, useManagers } from "./queries";
import { useBeginOrder } from "./useBeginOrder";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "deliver_on"];
// `quotation` only comes with an address, from the page of a quotation
const FILTERS = ["q", "status", "manager", "customer", "quotation", "state"] as const;
const uuid = (text?: string) => (UUID.test(text ?? "") ? text : undefined);

/** Those who see no prices cannot make orders. */
function useMayBegin() {
  const { can } = useCompany();
  return can("customer_orders:create") && can("prices:read");
}

function useColumns(withCustomer: boolean): NonNullable<TableProps<OrderInList>["columns"]> {
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
  return [
    {
      key: "code",
      title: t("vendor.code"),
      sorter: withCustomer,
      render: (_, one) => (
        <Space size={8} wrap>
          <Link to={path(`/customer-orders/${one.id}`)}>{one.code}</Link>
          {one.deleted && <StatusTag tone="neutral">{t("order.state.deleted")}</StatusTag>}
        </Space>
      ),
    },
    ...(withCustomer ? [{ title: t("customer"), dataIndex: "customer_name" }] : []),
    { title: t("order.reference"), render: (_, one) => one.customer_reference ?? "–" },
    { title: t("customer.status"), render: (_, one) => <OrderStatusTag {...one} /> },
    {
      key: "deliver_on",
      title: t("order.deliverOn"),
      sorter: withCustomer,
      render: (_, one) => one.deliver_on ?? "–",
    },
    {
      title: t("order.goods"),
      render: (_, { stocked_lines, ready_lines }) =>
        stocked_lines ? t("order.goods.count", { ready: ready_lines, all: stocked_lines }) : "–",
    },
    ...(can("prices:read")
      ? [
          {
            title: t("quotation.gross"),
            align: "right" as const,
            render: (_: unknown, { gross, currency }: OrderInList) =>
              gross == null ? "–" : `${decimal(gross, 2)} ${currency}`,
          },
        ]
      : []),
    { title: t("customer.manager"), render: (_, one) => one.manager_name ?? "–" },
  ];
}

/** PG-SAL-01 (FR-SAL-02). */
export function OrdersPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const managers = useManagers();
  const findCustomers = useFindCustomers();
  const mayBegin = useMayBegin();
  const columns = useColumns(true);
  const { dialog, open, close } = useDialog<true>();
  const begin = useBeginOrder(close);
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const [manager_id, customer_id] = [uuid(filters.manager), uuid(filters.customer)];
  // its name, when the address has named it
  const customer = useQuery({
    queryKey: key("customers", "people", customer_id ?? ""),
    queryFn: () => readCustomer(api, customer_id!),
    enabled: customer_id !== undefined && can("customers:read"),
  });
  const query = {
    ...{ page: state.page, q: filters.q, manager_id, customer_id },
    quotation_id: uuid(filters.quotation),
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    status: known(ORDER_STATUSES, filters.status),
    deleted: filters.state === "deleted" || undefined,
  };
  const orders = useQuery({
    queryKey: key("customer-orders", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/customer-orders", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("orders")}
        actions={
          mayBegin &&
          can("customers:read") && (
            <Button type="primary" onClick={() => open(true)}>
              {t("order.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField label={t("orders.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(ORDER_STATUSES).map(([value, text]) => ({
            value,
            label: t(text),
          }))}
        />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          aria-label={t("customer.manager")}
          placeholder={t("customer.manager")}
          value={manager_id}
          onChange={(manager?: string) => filter({ manager })}
          options={(managers.data ?? []).map(({ id, name }) => ({ value: id, label: name }))}
        />
        {can("customers:read") && (
          <RecordSelect
            allowClear
            label={t("customer")}
            placeholder={t("customer")}
            queryKey={key("customers")}
            find={findCustomers}
            record={customer.data}
            value={customer_id}
            onChange={(id) => filter({ customer: id })}
          />
        )}
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t("order.state.deleted") }]}
        />
      </ListFilters>
      <DataList<OrderInList>
        query={orders}
        state={state}
        empty={t("orders.empty")}
        columns={columns}
      />
      {dialog && (
        <FormDialog<{ customer_id: string }>
          title={t("order.new")}
          action={t("order.begin")}
          submit={begin}
          onClose={close}
        >
          <RecordField
            name="customer_id"
            label={t("customer")}
            queryKey={key("customers")}
            find={findCustomers}
          />
        </FormDialog>
      )}
    </>
  );
}

/** PG-SAL-02 */
export function OrderPage() {
  const { orderId = "" } = useParams();
  return <OneOrder key={orderId} id={orderId} />;
}

function OneOrder({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("customer-orders", "one", id),
    queryFn: () =>
      call(api.GET("/api/v1/customer-orders/{order_id}", { params: { path: { order_id: id } } })),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(order) => <OrderEditor order={order} />}</QueryView>;
}

const SHOWN = 10;

/** On the page of a customer or of a quotation. */
export function OrdersOf(props: {
  customer?: { id: string; deleted: boolean };
  quotation?: { id: string; code: string; deleted: boolean; status: string };
  /** Something was typed on the page and not saved: it would not be in the order. */
  unsaved?: boolean;
}) {
  const { customer, quotation, unsaved } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const mayBegin = useMayBegin() && (!quotation || can("quotations:read"));
  const columns = useColumns(false);
  const { dialog, open, close } = useDialog<string>();
  const begin = useBeginOrder(close);
  const start = useSubmit(() =>
    begin(quotation ? { quotation_id: quotation.id } : { customer_id: customer!.id }),
  );
  const query = { customer_id: customer?.id, quotation_id: quotation?.id, page_size: SHOWN };
  const orders = useQuery({
    queryKey: key("customer-orders", "list", "of", customer?.id ?? quotation!.id),
    queryFn: () => call(api.GET("/api/v1/customer-orders", { params: { query } })),
  });
  const fits = quotation ? quotation.status === "accepted" : true;
  if (quotation && !fits && !orders.data?.total) return null;
  const deleted = (customer ?? quotation)!.deleted;
  const present = orders.data?.items.map(({ code }) => code).join(", ");
  return (
    <section className="interactions" aria-label={t("orders")}>
      <div className="interactions__header">
        <Typography.Title level={2}>{t("orders")}</Typography.Title>
        {mayBegin && !deleted && fits && (
          <Button
            type={quotation && !present ? "primary" : "default"}
            loading={start.pending}
            disabled={unsaved || (quotation && !orders.data)}
            title={unsaved ? t("quotation.saveFirst") : undefined}
            onClick={() => (quotation && present ? open(present) : void start.run())}
          >
            {t(quotation ? "order.fromQuotation" : "order.new")}
          </Button>
        )}
      </div>
      <ErrorAlert error={start.error} />
      <QueryView query={orders}>
        {({ items, total }) => (
          <>
            <Table<OrderInList>
              rowKey="id"
              size="small"
              dataSource={items}
              pagination={false}
              scroll={{ x: "max-content" }}
              locale={{ emptyText: t("orders.empty") }}
              columns={columns}
            />
            {total > SHOWN && (
              <Link
                to={path(
                  `/customer-orders?${
                    customer ? `customer=${customer.id}` : `quotation=${quotation!.id}`
                  }`,
                )}
              >
                {t("orders.all", { n: total })}
              </Link>
            )}
          </>
        )}
      </QueryView>
      {dialog && quotation && (
        <ConfirmDialog
          title={t("order.another.title", { name: quotation.code })}
          action={t("order.another")}
          onConfirm={() => begin({ quotation_id: quotation.id })}
          onClose={close}
        >
          {t("order.another.text", { orders: dialog })}
        </ConfirmDialog>
      )}
    </section>
  );
}
