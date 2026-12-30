import { call, type components } from "@mrp/api-client";
import {
  DataList,
  dayFromToday,
  ListFilters,
  PageHeader,
  SearchField,
  useDecimal,
  useDialog,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Checkbox, Select, Typography, type TableProps } from "antd";
import { Link } from "react-router";

import { DayFilter, dayIn } from "../../components/DayFilter";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CountDialog, NewLotDialog } from "./dialogs";
import { CURRENCY, STOCK, useLocations } from "./fields";
import { StockCheckNotice } from "./StockCheckNotice";

type Level = components["schemas"]["StockLevel"];

const FILTERS = ["q", "location_id", "on", "empty"] as const;
export const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** The locations as a filter. */
export function LocationFilter(props: { value?: string; onChange: (id?: string) => void }) {
  const t = useT();
  const places = useLocations();
  return (
    <Select
      allowClear
      showSearch
      optionFilterProp="label"
      aria-label={t("location")}
      placeholder={t("location")}
      value={props.value}
      onChange={props.onChange}
      options={(places.data ?? []).map(({ id, code }) => ({ value: id, label: code }))}
    />
  );
}

/** PG-INV-04: what is there, or was on an earlier day (FR-INV-01, 11). */
export function StockPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const { dialog, open, close } = useDialog<{ count: Level } | "new">();
  const costs = can("costs:read");
  const today = dayFromToday();
  const chosenDay = dayIn(filters.on);
  const day = chosenDay && chosenDay > today ? today : chosenDay;
  const on = day === today ? undefined : day;
  const sortable = [
    "code",
    "name",
    "on_hand",
    "available",
    "projected",
    ...(costs ? ["value"] : []),
  ];
  const query = {
    page: state.page,
    q: filters.q,
    sort: sortable.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    location_id: UUID.test(filters.location_id ?? "") ? filters.location_id : undefined,
    on,
    also_empty: filters.empty ? true : undefined,
  };
  const stock = useQuery({
    queryKey: key(STOCK, "levels", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/stock", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const columns: NonNullable<TableProps<Level>["columns"]> = [
    { key: "code", title: t("item.code"), dataIndex: "code", sorter: true },
    {
      key: "name",
      title: t("item.name"),
      sorter: true,
      render: (_, { id, name }) => <Link to={path(`/items/${id}`)}>{name}</Link>,
    },
    {
      key: "on_hand",
      title: t("stock.onHand"),
      align: "right",
      sorter: true,
      render: (_, row) => `${decimal(row.on_hand)} ${row.unit_name}`,
    },
  ];
  if (!on)
    columns.push(
      {
        title: t("stock.booked"),
        align: "right",
        render: (_, { booked }) => decimal(booked ?? "0"),
      },
      {
        title: t("stock.missing"),
        align: "right",
        render: (_, { missing }) => decimal(missing ?? "0"),
      },
      {
        key: "available",
        title: t("stock.available"),
        align: "right",
        sorter: true,
        render: (_, { available }) => decimal(available ?? "0"),
      },
      {
        title: t("stock.expected"),
        align: "right",
        render: (_, { expected }) => decimal(expected ?? "0"),
      },
      {
        key: "projected",
        title: t("stock.projected"),
        align: "right",
        sorter: true,
        render: (_, { projected }) => decimal(projected ?? "0"),
      },
    );
  if (costs)
    columns.push(
      {
        title: `${t("stock.averageCost")} (${CURRENCY})`,
        align: "right",
        render: (_, { average_cost: cost }) => decimal(cost ?? "0", 2),
      },
      {
        key: "value",
        title: `${t("stock.value")} (${CURRENCY})`,
        align: "right",
        sorter: true,
        render: (_, { value }) => decimal(value ?? "0", 2),
      },
    );
  if (can("stock:update") && !on)
    columns.push({
      title: t("actions"),
      render: (_, row) => (
        <Button
          size="small"
          aria-label={`${t("count")}: ${row.name}`}
          onClick={() => open({ count: row })}
        >
          {t("count")}
        </Button>
      ),
    });
  return (
    <>
      <PageHeader
        title={on ? t("stock.onDay", { day: on }) : t("stock")}
        actions={
          can("stock:create") && (
            <Button type="primary" onClick={() => open("new")}>
              {t("lot.new")}
            </Button>
          )
        }
      />
      <StockCheckNotice />
      <ListFilters state={state}>
        <SearchField label={t("items.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        <LocationFilter
          value={filters.location_id}
          onChange={(location_id) => filter({ location_id })}
        />
        <DayFilter
          label={t("stock.day")}
          value={day}
          max={today}
          onChosen={(next) => filter({ on: next })}
        />
        <Checkbox
          checked={Boolean(filters.empty)}
          onChange={(event) => filter({ empty: event.target.checked ? "yes" : undefined })}
        >
          {t("stock.alsoEmpty")}
        </Checkbox>
      </ListFilters>
      {costs && stock.data?.value != null && (
        <Typography.Paragraph>
          {t("stock.total")}:{" "}
          <strong>
            {decimal(stock.data.value, 2)} {CURRENCY}
          </strong>
        </Typography.Paragraph>
      )}
      <DataList<Level> query={stock} state={state} empty={t("stock.empty")} columns={columns} />
      {dialog === "new" && <NewLotDialog onClose={close} />}
      {dialog && dialog !== "new" && (
        <CountDialog item={dialog.count} locationId={query.location_id} onClose={close} />
      )}
    </>
  );
}
