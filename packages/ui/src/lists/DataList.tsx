import type { UseQueryResult } from "@tanstack/react-query";
import { Button, Table, type TableProps } from "antd";

import { QueryView } from "../errors/ErrorPanel";
import { useLanguage } from "../i18n/language";
import { useUiT } from "../i18n/messages";
import type { ListState } from "./useListState";

export interface DataPage<T> {
  items: T[];
  page_size: number;
  total: number;
  /** There are more than `total`. */
  more: boolean;
}

const orderOf = (key: string, sort?: string) =>
  sort === key ? "ascend" : sort === `-${key}` ? "descend" : null;

/** A list that the server pages, for queries with `placeholderData: keepPreviousData`. */
export function DataList<T extends { id: string }>(props: {
  query: UseQueryResult<DataPage<T>, Error>;
  state: ListState;
  /** One with `sorter: true` is sorted by the server; its `key` is the name for that. */
  columns: NonNullable<TableProps<T>["columns"]>;
  /** While there is nothing at all, not only nothing for the filters. */
  empty: string;
}) {
  const { query, state, columns, empty } = props;
  const t = useUiT();
  const lang = useLanguage((s) => s.lang);
  const count = (total: number, more: boolean) =>
    t(more ? "list.more" : "list.total", { total: total.toLocaleString(lang) });
  return (
    <QueryView query={query}>
      {({ items, page_size, total, more }) => (
        <Table<T>
          rowKey="id"
          dataSource={items}
          scroll={{ x: true }} // a wide list scrolls, not the page
          columns={columns.map((column) =>
            column.sorter ? { ...column, sortOrder: orderOf(String(column.key), state.sort) } : column,
          )}
          onChange={(_pagination, _filters, sorter, { action }) => {
            if (action !== "sort" || Array.isArray(sorter)) return;
            const { order, columnKey } = sorter;
            state.sortBy(order ? `${order === "descend" ? "-" : ""}${String(columnKey)}` : undefined);
          }}
          loading={query.isPlaceholderData}
          locale={{
            emptyText: total > 0 ? (
              // an old address: the list has become shorter
              <>
                <p>{t("list.noPage")}</p>
                <Button onClick={() => state.toPage(1)}>{t("list.toFirst")}</Button>
              </>
            ) : state.filtered ? (
              <>
                <p>{t("list.nothingFound")}</p>
                <Button onClick={state.clear}>{t("list.clear")}</Button>
              </>
            ) : (
              empty
            ),
          }}
          pagination={{
            current: state.page,
            pageSize: page_size,
            total,
            onChange: state.toPage,
            showSizeChanger: false,
            showTotal: () => <span role="status">{count(total, more)}</span>,
          }}
        />
      )}
    </QueryView>
  );
}
