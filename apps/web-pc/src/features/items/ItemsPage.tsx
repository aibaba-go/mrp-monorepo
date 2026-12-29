import { call, type components } from "@mrp/api-client";
import {
  DataList,
  ListFilters,
  PageHeader,
  SearchField,
  StatusTag,
  useDecimal,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space, type TableProps } from "antd";
import { Link, useNavigate } from "react-router";

import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CURRENCY } from "./fields";
import { useGroups } from "./queries";

type Item = components["schemas"]["ItemSummary"];

const FILTERS = ["q", "group_id", "source", "sellable", "state"] as const;
const SOURCES = { made: "item.source.made", purchased: "item.source.purchased" } as const;
const SELLABLE = { yes: "items.sellable", no: "items.sellable.no" } as const;
const STATES = {
  active: "item.state.active",
  draft: "item.state.draft",
  deleted: "item.state.deleted",
} as const;

/** Somebody can write anything into an address. */
const known = <K extends string>(all: Record<K, unknown>, value?: string): K | undefined =>
  value && value in all ? (value as K) : undefined;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** PG-ITM-01 (FR-ITM-14). */
export function ItemsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const decimal = useDecimal();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const prices = can("prices:read");
  const shown = known(STATES, filters.state);
  const query = {
    page: state.page,
    q: filters.q,
    sort: ["code", "name", ...(prices ? ["selling_price"] : [])].includes(
      state.sort?.replace(/^-/, "") ?? "",
    )
      ? state.sort
      : undefined,
    group_id: UUID.test(filters.group_id ?? "") ? filters.group_id : undefined,
    source: known(SOURCES, filters.source),
    is_sellable: filters.sellable ? filters.sellable !== "no" : undefined,
    ...(shown === "deleted" ? { deleted: true } : { state: shown }),
  };
  const items = useQuery({
    queryKey: key("items", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/items", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const groups = useGroups();

  const choice = (name: (typeof FILTERS)[number], label: TextKey, texts: Record<string, TextKey>) => (
    <Select
      allowClear
      aria-label={t(label)}
      placeholder={t(label)}
      value={known(texts, filters[name])}
      onChange={(value?: string) => filter({ [name]: value })}
      options={Object.entries(texts).map(([value, text]) => ({ value, label: t(text) }))}
    />
  );
  const columns: NonNullable<TableProps<Item>["columns"]> = [
    { key: "code", title: t("item.code"), dataIndex: "code", sorter: true },
    {
      key: "name",
      title: t("item.name"),
      sorter: true,
      render: (_, item) => (
        <Space size={8} wrap>
          <Link to={path(`/items/${item.id}`)}>{item.name}</Link>
          {item.state === "draft" && (
            <StatusTag tone="warning">{t("item.state.draft")}</StatusTag>
          )}
          {item.deleted && <StatusTag tone="neutral">{t("item.state.deleted")}</StatusTag>}
        </Space>
      ),
    },
    { title: t("item.group"), dataIndex: "group_name" },
    { title: t("item.unit"), dataIndex: "unit_name" },
    { title: t("item.source"), render: (_, item) => t(SOURCES[item.source]) },
    {
      title: t("item.reorderPoint"),
      align: "right",
      render: (_, { reorder_point: point }) => (point == null ? "–" : decimal(point)),
    },
  ];
  if (prices)
    columns.push({
      key: "selling_price",
      title: `${t("item.price")} (${CURRENCY})`,
      align: "right",
      sorter: true,
      render: (_, { selling_price: price }) => (price == null ? "–" : decimal(price, 2)),
    });

  return (
    <>
      <PageHeader
        title={t("items")}
        actions={
          can("items:create") && (
            <Button type="primary" onClick={() => void navigate(path("/items/new"))}>
              {t("item.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField label={t("items.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          aria-label={t("item.group")}
          placeholder={t("item.group")}
          value={filters.group_id}
          onChange={(group_id?: string) => filter({ group_id })}
          options={(groups.data ?? []).map(({ id, name }) => ({ value: id, label: name }))}
        />
        {choice("source", "item.source", SOURCES)}
        {choice("sellable", "item.isSellable", SELLABLE)}
        {choice("state", "item.state", STATES)}
      </ListFilters>
      <DataList<Item> query={items} state={state} empty={t("items.empty")} columns={columns} />
    </>
  );
}
