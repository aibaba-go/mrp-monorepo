import { call } from "@mrp/api-client";
import {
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
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Select, Space, Table, Typography, type TableProps } from "antd";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { RecordField, RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { PURCHASE_STATUSES, type PurchaseInList } from "./orderFields";
import { PurchaseEditor, PurchaseStatusTag } from "./PurchaseEditor";
import { usePurchaseManagers } from "./usePurchaseManagers";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "expected_on"];
const FILTERS = ["q", "status", "vendor", "manager", "state"] as const;

/** Those who see no costs cannot make orders. */
function useMayBegin() {
  const { can } = useCompany();
  return can("purchase_orders:create") && can("costs:read");
}

/** Makes an order and opens it, after its dialog is closed: until then the dialog would ask about
 * what was typed. */
function useBegin(close?: () => void) {
  const { api, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const [made, setMade] = useState<string>();
  useEffect(() => {
    if (made) void navigate(path(`/purchase-orders/${made}`));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  return async (body: { vendor_id: string }) => {
    const params = { header: { "idempotency-key": submissionKey(body) } };
    const { id } = await call(api.POST("/api/v1/purchase-orders", { params, body }));
    void queryClient.invalidateQueries({ queryKey: key("purchase-orders", "list") });
    close?.();
    setMade(id);
  };
}

function useFindVendors() {
  const { api } = useCompany();
  return async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/vendors", { params: { query } }))).items;
  };
}

function useColumns(withVendor: boolean): NonNullable<TableProps<PurchaseInList>["columns"]> {
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
  return [
    {
      key: "code",
      title: t("vendor.code"),
      sorter: withVendor,
      render: (_, one) => (
        <Space size={8} wrap>
          <Link to={path(`/purchase-orders/${one.id}`)}>{one.code}</Link>
          {one.deleted && <StatusTag tone="neutral">{t("purchase.state.deleted")}</StatusTag>}
        </Space>
      ),
    },
    ...(withVendor ? [{ title: t("vendor"), dataIndex: "vendor_name" }] : []),
    { title: t("purchase.reference"), render: (_, one) => one.vendor_reference ?? "–" },
    { title: t("customer.status"), render: (_, one) => <PurchaseStatusTag {...one} /> },
    {
      key: "expected_on",
      title: t("purchase.expectedOn"),
      sorter: withVendor,
      render: (_, one) => one.expected_on ?? "–",
    },
    {
      title: t("order.goods"),
      render: (_, { status, lines, received_lines }) =>
        status === "ordered" || status === "received"
          ? t("purchase.count", { received: received_lines, all: lines })
          : "–",
    },
    ...(can("costs:read")
      ? [
          {
            title: t("quotation.gross"),
            align: "right" as const,
            render: (_: unknown, { gross, currency }: PurchaseInList) =>
              gross == null ? "–" : `${decimal(gross, 2)} ${currency}`,
          },
        ]
      : []),
    { title: t("customer.manager"), render: (_, one) => one.manager_name ?? "–" },
  ];
}

/** PG-PUR-01 (FR-PUR-16). */
export function PurchasesPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const findVendors = useFindVendors();
  const mayBegin = useMayBegin();
  const columns = useColumns(true);
  const { dialog, open, close } = useDialog<true>();
  const begin = useBegin(close);
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const [vendor_id, manager_id] = [filters.vendor, filters.manager].map((one) =>
    UUID.test(one ?? "") ? one : undefined,
  );
  const managers = usePurchaseManagers();
  // its name, when the address has named it
  const vendor = useQuery({
    queryKey: key("vendors", "name", vendor_id ?? ""),
    queryFn: () =>
      call(api.GET("/api/v1/vendors/{vendor_id}", { params: { path: { vendor_id: vendor_id! } } })),
    enabled: vendor_id !== undefined && can("vendors:read"),
  });
  const query = {
    ...{ page: state.page, q: filters.q, vendor_id, manager_id },
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    status: known(PURCHASE_STATUSES, filters.status),
    deleted: filters.state === "deleted" || undefined,
  };
  const orders = useQuery({
    queryKey: key("purchase-orders", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/purchase-orders", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("purchases")}
        actions={
          mayBegin &&
          can("vendors:read") && (
            <Button type="primary" onClick={() => open(true)}>
              {t("purchase.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("purchases.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(PURCHASE_STATUSES).map(([value, text]) => ({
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
        {can("vendors:read") && (
          <RecordSelect
            allowClear
            label={t("vendor")}
            placeholder={t("vendor")}
            queryKey={key("vendors")}
            find={findVendors}
            record={vendor.data}
            value={vendor_id}
            onChange={(id) => filter({ vendor: id })}
          />
        )}
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t("purchase.state.deleted") }]}
        />
      </ListFilters>
      <DataList<PurchaseInList>
        query={orders}
        state={state}
        empty={t("purchases.empty")}
        columns={columns}
      />
      {dialog && (
        <FormDialog<{ vendor_id: string }>
          title={t("purchase.new")}
          action={t("order.begin")}
          submit={begin}
          onClose={close}
        >
          <RecordField
            name="vendor_id"
            label={t("vendor")}
            queryKey={key("vendors")}
            find={findVendors}
          />
        </FormDialog>
      )}
    </>
  );
}

/** PG-PUR-02 */
export function PurchasePage() {
  const { orderId = "" } = useParams();
  return <OnePurchase key={orderId} id={orderId} />;
}

function OnePurchase({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("purchase-orders", "one", id),
    queryFn: () =>
      call(api.GET("/api/v1/purchase-orders/{order_id}", { params: { path: { order_id: id } } })),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(order) => <PurchaseEditor order={order} />}</QueryView>;
}

const SHOWN = 10;

/** On the page of a vendor. */
export function PurchasesOfVendor(props: { vendor: { id: string; deleted: boolean } }) {
  const { vendor } = props;
  const t = useT();
  const { api, key, path } = useCompany();
  const mayBegin = useMayBegin();
  const columns = useColumns(false);
  const begin = useBegin();
  const start = useSubmit(() => begin({ vendor_id: vendor.id }));
  const query = { vendor_id: vendor.id, page_size: SHOWN };
  const orders = useQuery({
    queryKey: key("purchase-orders", "list", "of", vendor.id),
    queryFn: () => call(api.GET("/api/v1/purchase-orders", { params: { query } })),
  });
  return (
    <section className="stock-section" aria-label={t("purchases")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("purchases")}</Typography.Title>
        {mayBegin && !vendor.deleted && (
          <Button loading={start.pending} onClick={() => void start.run()}>
            {t("purchase.new")}
          </Button>
        )}
      </div>
      <ErrorAlert error={start.error} />
      <QueryView query={orders}>
        {({ items, total }) => (
          <>
            <Table<PurchaseInList>
              rowKey="id"
              size="small"
              dataSource={items}
              pagination={false}
              scroll={{ x: "max-content" }}
              locale={{ emptyText: t("purchases.empty") }}
              columns={columns}
            />
            {total > SHOWN && (
              <Link to={path(`/purchase-orders?vendor=${vendor.id}`)}>
                {t("purchases.all", { n: total })}
              </Link>
            )}
          </>
        )}
      </QueryView>
    </section>
  );
}
