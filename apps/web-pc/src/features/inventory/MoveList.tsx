import { call } from "@mrp/api-client";
import { DataList, known, useDecimal, useListState, useMoment } from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { TableProps } from "antd";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CURRENCY, ORDER_PAGES, REASONS, STOCK, type Move } from "./fields";

const FILTERS = ["reason"] as const;

/** Those that have a page. */
const DOCUMENTS: Record<string, { page: string; needs: string }> = {
  ...ORDER_PAGES,
  purchase_order: { page: "purchase-orders", needs: "purchase_orders:read" },
  shipment: { page: "shipments", needs: "shipments:read" },
};

/** The ledger: of one lot, or of a period (FR-INV-10). */
export function MoveList(props: { lotId?: string; since?: string; until?: string }) {
  const { lotId, since, until } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const moment = useMoment();
  const state = useListState(FILTERS);
  const query = {
    page: state.page,
    lot_id: lotId,
    since,
    until,
    reason: known(REASONS, state.filters.reason),
  };
  const moves = useQuery({
    queryKey: key(STOCK, "moves", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/stock-moves", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const signed = (text: string) => (/^(-|0$)/.test(text) ? decimal(text) : `+${decimal(text)}`);
  const columns: NonNullable<TableProps<Move>["columns"]> = [
    { title: t("log.time"), render: (_, { moved_at }) => moment(moved_at) },
    ...(lotId
      ? []
      : [
          {
            title: t("lot"),
            render: (_: unknown, move: Move) => (
              <Link to={path(`/lots/${move.lot_id}`)}>{move.lot_code}</Link>
            ),
          },
          {
            title: t("log.kind.item"),
            render: (_: unknown, move: Move) => `${move.item_code} ${move.item_name}`,
          },
        ]),
    {
      title: t("move.reason"),
      render: (_, move) =>
        move.document_kind && can(DOCUMENTS[move.document_kind]?.needs ?? "") ? (
          <Link to={path(`/${DOCUMENTS[move.document_kind]!.page}/${move.document_id}`)}>
            {t(REASONS[move.reason])} ({move.document_code})
          </Link>
        ) : (
          t(REASONS[move.reason]) + (move.document_code ? ` (${move.document_code})` : "")
        ),
    },
    { title: t("location"), dataIndex: "location_code" },
    {
      title: t("stock.quantity"),
      align: "right",
      render: (_, move) => `${signed(move.quantity)} ${move.unit_name}`,
    },
    ...(lotId
      ? [
          {
            title: t("move.balance"),
            align: "right" as const,
            render: (_: unknown, { balance }: Move) => decimal(balance ?? "0"),
          },
        ]
      : []),
    ...(can("costs:read")
      ? [
          {
            title: `${t("stock.value")} (${CURRENCY})`,
            align: "right" as const,
            render: (_: unknown, { value }: Move) => decimal(value ?? "0", 2),
          },
        ]
      : []),
    {
      title: t("log.person"),
      render: (_, { actor_kind, actor_name }) =>
        actor_name ?? t(actor_kind === "operator" ? "log.operator" : "log.system"),
    },
  ];
  return <DataList<Move> query={moves} state={state} empty={t("moves.empty")} columns={columns} />;
}
