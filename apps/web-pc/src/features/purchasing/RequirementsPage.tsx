import { ApiError, call, type components } from "@mrp/api-client";
import {
  ErrorAlert,
  known,
  ListFilters,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useDecimal,
  useListState,
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Input, Select, Space, Table, Tabs, type TableProps } from "antd";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { RecordSelect } from "../../components/fields";
import { isDecimal, plainNumber } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { ORDER_PAGES } from "../inventory";
import "./purchases.css";
import { useFindVendors } from "./useFindVendors";

type Schemas = components["schemas"];
type Requirement = Schemas["RequirementRow"];
type Reorder = Schemas["ReorderRow"];
type Row = Requirement | Reorder;
interface Typed {
  quantity?: string;
  vendor_id?: string;
}

const FILTERS = ["q", "list"] as const;
const CHANGED = ["ordered_meanwhile", "requirements_changed"];
const LISTS = { orders: "requirements.orders", stock: "requirements.stock" } as const;
const isReorder = (row: Row): row is Reorder => "reorder_point" in row;
/** An item and a gap could have the same ID only by accident, but they are not the same row. */
const keyOf = (row: Row) => `${isReorder(row) ? "stock" : "orders"}:${row.id}`;

/** The page that plans what is missing of an item that is made. */
const productionOf = (row: Row) => {
  const due = isReorder(row) ? undefined : row.needed_on;
  const asked = { item: row.item_id, quantity: row.suggested, ...(due && { due }) };
  return `/manufacturing-orders/new?${new URLSearchParams(asked)}`;
};

/** PG-PUR-04 and PG-INV-05: what has to be bought (FR-PUR-08, 09, FR-INV-13). */
export function RequirementsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const [typed, setTyped] = useState<Record<string, Typed>>({});
  // As they were when they were chosen, also while a search hides them: the server refuses them
  // when somebody has ordered them since.
  const [chosen, setChosen] = useState<Record<string, Row>>({});
  const [incomplete, setIncomplete] = useState(false);
  const [made, setMade] = useState<Schemas["MadePurchaseOrder"][]>([]);
  const mayOrder = can("purchase_orders:create") && can("costs:read");
  const query = useQuery({
    queryKey: key("purchase-orders", "requirements", filters.q ?? ""),
    queryFn: () => call(api.GET("/api/v1/requirements", { params: { query: { q: filters.q } } })),
    placeholderData: keepPreviousData,
  });
  const quantityOf = (row: Row) => typed[keyOf(row)]?.quantity ?? row.suggested;
  const vendorOf = (row: Row) => typed[keyOf(row)]?.vendor_id ?? row.offers[0]?.vendor_id;
  const change = (row: Row, more: Typed) => {
    setIncomplete(false);
    setTyped((before) => ({ ...before, [keyOf(row)]: { ...before[keyOf(row)], ...more } }));
  };
  const all: Row[] = [...(query.data?.requirements ?? []), ...(query.data?.reorders ?? [])];
  const rows = Object.values(chosen);
  const vendors = new Set(rows.map(vendorOf));
  const order = useSubmit(async () => {
    const lines = rows.map((row) => ({
      ...{ id: row.id, is_reorder: isReorder(row), seen: row.seen },
      suggested: row.suggested,
      ...{ quantity: plainNumber(quantityOf(row)), vendor_id: vendorOf(row) },
    }));
    const fine = lines.every(
      ({ quantity, vendor_id }) => vendor_id && isDecimal(quantity) && Number(quantity) > 0,
    );
    setIncomplete(!fine);
    if (!fine) return;
    const begin = () => {
      setChosen({});
      setTyped({});
    };
    const body = { lines } as Schemas["RequirementsToOrder"];
    const params = { header: { "idempotency-key": submissionKey(body) } };
    try {
      setMade(await call(api.POST("/api/v1/requirements/order", { params, body })));
      begin();
    } catch (error) {
      // The list is another one now: nothing of what was typed for the old one counts.
      if (error instanceof ApiError && CHANGED.includes(error.code)) begin();
      throw error;
    } finally {
      await queryClient.invalidateQueries({ queryKey: key("purchase-orders") });
    }
  });
  const tab = known(LISTS, filters.list) ?? "orders";
  const table = {
    ...{ quantityOf, vendorOf, change, mayOrder },
    chosen: Object.keys(chosen),
    onChosen: (keys: string[], of: string) => {
      setIncomplete(false);
      setMade([]);
      // those of the other list stay
      const others = Object.keys(chosen).filter((one) => !one.startsWith(of));
      const found = new Map(all.map((row) => [keyOf(row), row]));
      const next = [...others, ...keys].map((one) => [one, chosen[one] ?? found.get(one)!]);
      setChosen(Object.fromEntries(next) as Record<string, Row>);
    },
  };
  return (
    <>
      <PageHeader
        title={t("requirements")}
        actions={
          mayOrder && (
            <Button
              type="primary"
              disabled={rows.length === 0}
              loading={order.pending}
              onClick={() => void order.run()}
            >
              {t("requirements.order", { n: vendors.size })}
            </Button>
          )
        }
      />
      <ErrorAlert error={order.error} />
      {incomplete && (
        <Alert type="error" showIcon role="alert" message={t("requirements.incomplete")} />
      )}
      {made.length > 0 && (
        <Alert
          type="success"
          showIcon
          role="status"
          message={
            <Space wrap>
              {t("requirements.made")}
              {made.map(({ id, code }) => (
                <Link key={id} to={path(`/purchase-orders/${id}`)}>
                  {code}
                </Link>
              ))}
            </Space>
          }
        />
      )}
      <ListFilters state={state}>
        <SearchField
          label={t("requirements.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        {rows.length > 0 && (
          <Space>
            {t("requirements.chosen", { n: rows.length })}
            <Button size="small" onClick={() => setChosen({})}>
              {t("requirements.unchoose")}
            </Button>
          </Space>
        )}
      </ListFilters>
      <QueryView query={query}>
        {({ requirements, reorders, more }) => (
          <>
            <Tabs
              activeKey={tab}
              onChange={(list) => filter({ list: list === "orders" ? undefined : list })}
              items={[
                {
                  key: "orders",
                  label: `${t(LISTS.orders)} (${requirements.length})`,
                  children: <Rows<Requirement> rows={requirements} of="orders" {...table} />,
                },
                {
                  key: "stock",
                  label: `${t(LISTS.stock)} (${reorders.length})`,
                  children: <Rows<Reorder> rows={reorders} of="stock" {...table} />,
                },
              ]}
            />
            {more && <p>{t("requirements.more")}</p>}
          </>
        )}
      </QueryView>
    </>
  );
}

function Rows<R extends Row>(props: {
  rows: R[];
  of: keyof typeof LISTS;
  chosen: string[];
  onChosen: (keys: string[], of: string) => void;
  quantityOf: (row: Row) => string;
  vendorOf: (row: Row) => string | undefined;
  change: (row: Row, more: Typed) => void;
  mayOrder: boolean;
}) {
  const { rows, of, chosen, onChosen, quantityOf, vendorOf, change, mayOrder } = props;
  const t = useT();
  const { can, key, path } = useCompany();
  const decimal = useDecimal();
  const findVendors = useFindVendors();
  const navigate = useNavigate();
  const right = { align: "right" as const };
  const columns: NonNullable<TableProps<R>["columns"]> = [
    {
      title: t("log.kind.item"),
      render: (_, row) => (
        <Space size={8} wrap>
          <Link to={path(`/items/${row.item_id}`)}>
            {row.item_code} {row.item_name}
          </Link>
          {row.is_made &&
            (can("manufacturing_orders:create") ? (
              <Button
                size="small"
                aria-label={`${t("requirements.make")}: ${row.item_name}`}
                onClick={() => void navigate(path(productionOf(row)))}
              >
                {t("requirements.make")}
              </Button>
            ) : (
              <StatusTag tone="neutral">{t("requirements.made.item")}</StatusTag>
            ))}
        </Space>
      ),
    },
    ...(of === "orders"
      ? [
          {
            title: t("order"),
            render: (_: unknown, row: R) => {
              const { order_kind, order_id, order_code } = row as Requirement;
              const { page, needs } = ORDER_PAGES[order_kind];
              if (!can(needs)) return order_code;
              return <Link to={path(`/${page}/${order_id}`)}>{order_code}</Link>;
            },
          },
          {
            title: t("requirements.neededOn"),
            render: (_: unknown, row: R) => (row as Requirement).needed_on,
          },
          {
            title: t("requirements.orderBy"),
            render: (_: unknown, row: R) => {
              const { order_by, is_late } = row as Requirement;
              return (
                <>
                  {order_by}{" "}
                  {is_late && <StatusTag tone="warning">{t("requirements.late")}</StatusTag>}
                </>
              );
            },
          },
          {
            title: t("stock.missing"),
            ...right,
            render: (_: unknown, row: R) => `${decimal(row.missing)} ${row.unit_name}`,
          },
        ]
      : [
          {
            title: t("item.reorderPoint"),
            ...right,
            render: (_: unknown, row: R) =>
              `${decimal((row as Reorder).reorder_point)} ${row.unit_name}`,
          },
          {
            title: t("stock.projected"),
            ...right,
            render: (_: unknown, row: R) => decimal((row as Reorder).projected),
          },
        ]),
    {
      title: t("requirements.inOrders"),
      ...right,
      render: (_, row) => (row.in_orders === "0" ? "–" : decimal(row.in_orders)),
    },
    {
      title: t("vendor"),
      render: (_, row) => {
        if (row.is_made) return "–";
        const label = `${t("vendor")}: ${row.item_name}`;
        const select = (vendor_id?: string) => change(row, { vendor_id });
        if (row.offers.length === 0)
          return mayOrder && can("vendors:read") ? (
            <RecordSelect
              label={label}
              placeholder={t("requirements.noTerm")}
              queryKey={key("vendors")}
              find={findVendors}
              value={vendorOf(row)}
              onChange={select}
            />
          ) : (
            t("requirements.noTerm")
          );
        return (
          <Select
            aria-label={label}
            className="requirement-vendor"
            disabled={!mayOrder}
            value={vendorOf(row)}
            onChange={select}
            options={row.offers.map((one) => ({ value: one.vendor_id, label: one.vendor_name }))}
          />
        );
      },
    },
    ...(can("costs:read")
      ? [
          {
            title: t("quotation.unitPrice"),
            ...right,
            render: (_: unknown, row: R) => {
              const offer = row.offers.find((one) => one.vendor_id === vendorOf(row));
              if (offer?.price == null) return "–";
              const unit = offer.vendor_unit ?? row.unit_name;
              return `${decimal(offer.price, 2)} ${offer.currency} / ${unit}`;
            },
          },
        ]
      : []),
    {
      title: t("requirements.quantity"),
      render: (_, row) =>
        row.is_made || !mayOrder ? (
          decimal(row.suggested)
        ) : (
          <Input
            aria-label={`${t("requirements.quantity")}: ${row.item_name}`}
            className="requirement-quantity"
            autoComplete="off"
            inputMode="decimal"
            suffix={row.unit_name}
            value={quantityOf(row)}
            onChange={(event) => change(row, { quantity: event.target.value })}
          />
        ),
    },
  ];
  return (
    <Table<R>
      rowKey={keyOf}
      dataSource={rows}
      columns={columns}
      scroll={{ x: true }}
      pagination={{ pageSize: 50, hideOnSinglePage: true, showSizeChanger: false }}
      locale={{ emptyText: t(of === "orders" ? "requirements.none" : "requirements.none.stock") }}
      rowSelection={
        mayOrder
          ? {
              preserveSelectedRowKeys: true, // of those that a search hides
              selectedRowKeys: chosen.filter((one) => one.startsWith(of)),
              onChange: (keys) => onChosen(keys.map(String), of),
              getCheckboxProps: (row) => ({
                disabled: row.is_made,
                "aria-label": t("requirements.choose", { name: row.item_name }),
              }),
            }
          : undefined
      }
    />
  );
}
