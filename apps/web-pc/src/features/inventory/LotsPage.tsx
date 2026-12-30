import { call } from "@mrp/api-client";
import {
  DataList,
  known,
  ListFilters,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useDay,
  useDecimal,
  useDialog,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space, Table, Typography, type TableProps } from "antd";
import { Link } from "react-router";

import { ImportButton } from "../../components/ImportButton";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CountDialog, NewLotDialog } from "./dialogs";
import { CURRENCY, LOT_SOURCES, LOT_STATES, STOCK, type LotRow } from "./fields";
import "./inventory.css";
import { LocationFilter, UUID } from "./StockPage";

const FILTERS = ["q", "location_id", "state"] as const;

function useColumns(ofOneItem = false): NonNullable<TableProps<LotRow>["columns"]> {
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
  const day = useDay();
  return [
    {
      key: "code",
      title: t("lot"),
      sorter: !ofOneItem,
      render: (_, lot) => (
        <Space size={8}>
          <Link to={path(`/lots/${lot.id}`)}>{lot.code}</Link>
          {lot.status !== "received" && (
            <StatusTag tone="neutral">{t(LOT_STATES[lot.status])}</StatusTag>
          )}
        </Space>
      ),
    },
    ...(ofOneItem
      ? []
      : [
          {
            key: "item",
            title: t("log.kind.item"),
            sorter: true,
            render: (_: unknown, { item_id, item_code, item_name }: LotRow) => (
              <Link to={path(`/items/${item_id}`)}>
                {item_code} {item_name}
              </Link>
            ),
          },
        ]),
    {
      key: "location",
      title: t("location"),
      sorter: !ofOneItem,
      render: (_, lot) => (lot.expected_on ? "–" : lot.location_code),
    },
    {
      key: "remaining",
      title: t("lot.remaining"),
      align: "right",
      sorter: !ofOneItem,
      render: (_, lot) => `${decimal(lot.expected_quantity ?? lot.remaining)} ${lot.unit_name}`,
    },
    {
      title: t("lot.free"),
      align: "right",
      render: (_, lot) => decimal(lot.free),
    },
    ...(can("costs:read")
      ? [
          {
            title: `${t("lot.cost")} (${CURRENCY})`,
            align: "right" as const,
            render: (_: unknown, lot: LotRow) => decimal(lot.unit_cost ?? "0", 2),
          },
          {
            key: "value",
            title: `${t("stock.value")} (${CURRENCY})`,
            align: "right" as const,
            sorter: !ofOneItem,
            render: (_: unknown, lot: LotRow) => decimal(lot.value ?? "0", 2),
          },
        ]
      : []),
    { title: t("lot.source"), render: (_, { source }) => t(LOT_SOURCES[source]) },
    {
      key: "received_at",
      title: t("lot.received"),
      sorter: !ofOneItem,
      render: (_, { received_at, expected_on }) =>
        expected_on ? t("lot.expectedOn", { day: expected_on }) : day(received_at),
    },
  ];
}

/** PG-INV-01 (FR-INV-02). */
export function LotsPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const { dialog, open, close } = useDialog<"new">();
  const columns = useColumns();
  const sortable = columns.filter(({ sorter }) => sorter).map(({ key: name }) => name);
  const query = {
    page: state.page,
    q: filters.q,
    sort: sortable.includes(state.sort?.replace(/^-/, "")) ? state.sort : undefined,
    location_id: UUID.test(filters.location_id ?? "") ? filters.location_id : undefined,
    state: known(LOT_STATES, filters.state),
  };
  const lots = useQuery({
    queryKey: key(STOCK, "lots", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/lots", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("lots")}
        actions={
          <Space wrap>
            <ImportButton kind="stock" />
            {can("stock:create") && (
              <Button type="primary" onClick={() => open("new")}>
                {t("lot.new")}
              </Button>
            )}
          </Space>
        }
      />
      <ListFilters state={state}>
        <SearchField label={t("lots.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        <LocationFilter
          value={filters.location_id}
          onChange={(location_id) => filter({ location_id })}
        />
        <Select
          allowClear
          aria-label={t("status")}
          placeholder={t("lot.state.there")}
          value={known(LOT_STATES, filters.state)}
          onChange={(chosen?: string) => filter({ state: chosen })}
          options={Object.entries(LOT_STATES).map(([value, text]) => ({ value, label: t(text) }))}
        />
      </ListFilters>
      <DataList<LotRow> query={lots} state={state} empty={t("lots.empty")} columns={columns} />
      {dialog && <NewLotDialog onClose={close} />}
    </>
  );
}

const SHOWN = 20;

/** On the page of an item: where it is. */
export function StockOfItem(props: {
  item: {
    id: string;
    code: string;
    name: string;
    unit_name: string;
    is_stocked: boolean;
    state: string;
    deleted: boolean;
  };
}) {
  const { item } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const { dialog, open, close } = useDialog<"new" | "count">();
  const columns = useColumns(true);
  const lots = useQuery({
    queryKey: key(STOCK, "lots", "item", item.id),
    queryFn: () => {
      const query = { item_id: item.id, page_size: SHOWN, sort: "received_at" };
      return call(api.GET("/api/v1/lots", { params: { query } }));
    },
  });
  const level = useQuery({
    queryKey: key(STOCK, "levels", "item", item.id),
    queryFn: async () => {
      const query = { item_id: item.id };
      return (await call(api.GET("/api/v1/stock", { params: { query } }))).items[0] ?? null;
    },
  });
  const usable = item.is_stocked && item.state === "active" && !item.deleted;
  if (!usable && !lots.data?.total) return null;
  const onHand = level.data?.on_hand ?? "0";
  return (
    <section className="stock-section" aria-label={t("stock")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>
          {t("stock")}
          {level.data !== undefined && `: ${decimal(onHand)} ${item.unit_name}`}
        </Typography.Title>
        {level.data?.expected != null && level.data.expected !== "0" && (
          <span>
            {t("stock.expected")}: {decimal(level.data.expected)} {item.unit_name}
          </span>
        )}
        {level.data?.available != null && level.data.available !== onHand && (
          <span>
            {t("stock.available")}: {decimal(level.data.available)} {item.unit_name}
          </span>
        )}
        {usable && (
          <Space wrap>
            {can("stock:update") && <Button onClick={() => open("count")}>{t("count")}</Button>}
            {can("stock:create") && <Button onClick={() => open("new")}>{t("lot.new")}</Button>}
          </Space>
        )}
      </div>
      <QueryView query={lots}>
        {({ items, total }) => (
          <>
            <Table<LotRow>
              rowKey="id"
              dataSource={items}
              pagination={false}
              columns={columns}
              locale={{ emptyText: t("stock.none") }}
            />
            {total > items.length && (
              <Link to={path(`/lots?q=${encodeURIComponent(item.code)}`)}>
                {t("lots.all", { count: total })}
              </Link>
            )}
          </>
        )}
      </QueryView>
      {dialog === "new" && <NewLotDialog item={item} onClose={close} />}
      {dialog === "count" && <CountDialog item={item} onClose={close} />}
    </section>
  );
}
