import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  DataList,
  known,
  ListFilters,
  PageHeader,
  SearchField,
  StatusTag,
  useDecimal,
  useDialog,
  useListState,
  useMoment,
  useSend,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, type TableProps } from "antd";
import { Link } from "react-router";

import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CURRENCY, OFF_KINDS, OFF_STATES, STOCK, type WriteOff } from "./fields";

const FILTERS = ["q", "kind", "status"] as const;

/** PG-INV-07 (FR-INV-08). */
export function WriteOffsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const moment = useMoment();
  const send = useSend(key(STOCK));
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const { dialog, open, close } = useDialog<WriteOff>();
  const query = {
    page: state.page,
    q: filters.q,
    sort: ["code", "at"].includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    kind: known(OFF_KINDS, filters.kind),
    status: known(OFF_STATES, filters.status),
  };
  const offs = useQuery({
    queryKey: key(STOCK, "write-offs", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/write-offs", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const choice = (name: "kind" | "status", label: TextKey, texts: Record<string, TextKey>) => (
    <Select
      allowClear
      aria-label={t(label)}
      placeholder={t(label)}
      value={known(texts, filters[name])}
      onChange={(value?: string) => filter({ [name]: value })}
      options={Object.entries(texts).map(([value, text]) => ({ value, label: t(text) }))}
    />
  );
  const amount = (off: WriteOff) => `${decimal(off.quantity)} ${off.unit_name}`;
  const columns: NonNullable<TableProps<WriteOff>["columns"]> = [
    { key: "code", title: t("item.code"), dataIndex: "code", sorter: true },
    {
      key: "at",
      title: t("log.time"),
      sorter: true,
      render: (_, { written_off_at }) => moment(written_off_at),
    },
    { title: t("log.kind.item"), render: (_, off) => `${off.item_code} ${off.item_name}` },
    {
      title: t("lot"),
      render: (_, off) => <Link to={path(`/lots/${off.lot_id}`)}>{off.lot_code}</Link>,
    },
    { title: t("stock.quantity"), align: "right", render: (_, off) => amount(off) },
    ...(can("costs:read")
      ? [
          {
            title: `${t("stock.value")} (${CURRENCY})`,
            align: "right" as const,
            render: (_: unknown, { value }: WriteOff) => decimal(value ?? "0", 2),
          },
        ]
      : []),
    { title: t("off.kind"), render: (_, { kind }) => t(OFF_KINDS[kind]) },
    { title: t("off.note"), render: (_, { note }) => note ?? "–" },
    {
      title: t("status"),
      render: (_, { status }) => (
        <StatusTag tone={status === "valid" ? "success" : "neutral"}>
          {t(OFF_STATES[status])}
        </StatusTag>
      ),
    },
  ];
  if (can("stock:delete"))
    columns.push({
      title: t("actions"),
      render: (_, off) =>
        off.status === "valid" && (
          <Button
            size="small"
            aria-label={`${t("off.undo")}: ${off.code}`}
            onClick={() => open(off)}
          >
            {t("off.undo")}
          </Button>
        ),
    });
  return (
    <>
      <PageHeader title={t("offs")} />
      <ListFilters state={state}>
        <SearchField label={t("offs.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        {choice("kind", "off.kind", OFF_KINDS)}
        {choice("status", "status", OFF_STATES)}
      </ListFilters>
      <DataList<WriteOff> query={offs} state={state} empty={t("offs.empty")} columns={columns} />
      {dialog && (
        <ConfirmDialog
          title={t("off.undo.title", { name: dialog.code })}
          action={t("off.undo")}
          onConfirm={async () => {
            const params = { path: { write_off_id: dialog.id } };
            await send(api.POST("/api/v1/write-offs/{write_off_id}/undo", { params }));
            close();
          }}
          onClose={close}
        >
          {t("off.undo.text", { quantity: amount(dialog), lot: dialog.lot_code })}
        </ConfirmDialog>
      )}
    </>
  );
}
