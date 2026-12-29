import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  DataList,
  QueryView,
  SearchField,
  StatusTag,
  useDecimal,
  useDialog,
  useListState,
  useSend,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Space, Table, Typography, type TableProps } from "antd";
import { Link } from "react-router";

import { RowActions } from "../../components/RowActions";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Term, Vendor } from "./fields";
import "./PurchaseTerms.css";
import { TermDialog } from "./TermDialog";

type Dialog = { kind: "new" } | { kind: "edit" | "delete"; term: Term };

/** What the item page knows of an item. */
interface BoughtItem {
  id: string;
  code: string;
  name: string;
  source: string;
  unit_name: string;
  deleted: boolean;
}

/** On the page of an item (FR-ITM-07); nothing for one that is made and never was bought. */
export function PurchaseTermsOfItem({ item }: { item: BoughtItem }) {
  const t = useT();
  const { api, key } = useCompany();
  const terms = useQuery({
    queryKey: key("purchase-terms", "item", item.id),
    queryFn: () =>
      call(
        api.GET("/api/v1/items/{item_id}/purchase-terms", {
          params: { path: { item_id: item.id } },
        }),
      ),
  });
  const bought = item.source === "purchased";
  const section = useSection({ item, addable: bought && !item.deleted, editable: !item.deleted });
  if (!bought && !terms.data?.length) return null;
  return (
    <section className="purchase-terms" aria-label={t("terms")}>
      {section.header}
      <QueryView query={terms}>
        {(rows) => (
          <Table<Term>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={section.columns}
            locale={{ emptyText: t("terms.empty") }}
          />
        )}
      </QueryView>
      {section.dialogs}
    </section>
  );
}

const FILTERS = ["q"] as const;

/** On the page of a vendor. */
export function PurchaseTermsOfVendor({ vendor }: { vendor: Vendor }) {
  const t = useT();
  const { api, key } = useCompany();
  const state = useListState(FILTERS);
  const query = { page: state.page, q: state.filters.q };
  const terms = useQuery({
    queryKey: key("purchase-terms", "vendor", vendor.id, JSON.stringify(query)),
    queryFn: () =>
      call(
        api.GET("/api/v1/vendors/{vendor_id}/purchase-terms", {
          params: { path: { vendor_id: vendor.id }, query },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const section = useSection({ vendor, addable: !vendor.deleted, editable: !vendor.deleted });
  return (
    <section className="purchase-terms" aria-label={t("terms")}>
      {section.header}
      {(state.filtered || (terms.data?.total ?? 0) > (terms.data?.page_size ?? 0)) && (
        <SearchField
          label={t("terms.search")}
          value={state.filters.q}
          onSearch={(q) => state.filter({ q })}
        />
      )}
      <DataList<Term>
        query={terms}
        state={state}
        empty={t("terms.empty")}
        columns={section.columns}
      />
      {section.dialogs}
    </section>
  );
}

/** Title, columns and dialogs that both pages have. */
function useSection(options: {
  item?: BoughtItem;
  vendor?: Vendor;
  addable: boolean;
  editable: boolean;
}) {
  const { item, vendor, addable, editable } = options;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const send = useSend(key("purchase-terms"));
  const { dialog, open, close } = useDialog<Dialog>();
  const mayEdit = editable && can("vendors:update");
  const costs = can("costs:read");

  const header = (
    <div className="purchase-terms__header">
      <Typography.Title level={2}>{t("terms")}</Typography.Title>
      {addable && mayEdit && can("costs:update") && (
        <Button onClick={() => open({ kind: "new" })}>{t("term.new")}</Button>
      )}
    </div>
  );
  const other = (term: Term) => (item ? term.vendor_name : `${term.item_code} ${term.item_name}`);
  const columns: NonNullable<TableProps<Term>["columns"]> = [
    {
      title: t(item ? "vendor" : "log.kind.item"),
      render: (_, term) => (
        <Space size={8} wrap>
          <Link to={path(item ? `/vendors/${term.vendor_id}` : `/items/${term.item_id}`)}>
            {other(term)}
          </Link>
          {term.is_best && <StatusTag tone="success">{t("term.best")}</StatusTag>}
        </Space>
      ),
    },
    { title: t("term.priority"), align: "right", dataIndex: "priority" },
    { title: t("term.partNo"), render: (_, term) => term.vendor_part_no ?? "–" },
    {
      title: t("term.minimum"),
      align: "right",
      render: (_, term) =>
        term.min_quantity === "0"
          ? "–"
          : `${decimal(term.min_quantity)} ${term.vendor_unit ?? term.unit_name}`,
    },
    {
      title: t("vendor.leadTime"),
      align: "right",
      render: (_, term) => {
        const days = term.lead_time_days ?? term.vendor_lead_time_days;
        return days == null ? "–" : t("days.count", { days });
      },
    },
  ];
  // next to whom it is from: what people compare
  if (costs)
    columns.splice(1, 0, {
      title: t("term.price"),
      align: "right",
      render: (_, term) => (
        <>
          {decimal(term.price ?? "0", 2)} {term.currency} / {term.vendor_unit ?? term.unit_name}
          {term.vendor_unit && (
            <div className="purchase-terms__unit">
              {t("term.pricePerUnit", {
                price: `${decimal(term.price_per_unit ?? "0", 2)} ${term.currency}`,
                unit: term.unit_name,
              })}
            </div>
          )}
        </>
      ),
    });
  if (mayEdit)
    columns.push({
      title: t("actions"),
      render: (_, term) => (
        <RowActions
          name={other(term)}
          onEdit={() => open({ kind: "edit", term })}
          onDelete={() => open({ kind: "delete", term })}
        />
      ),
    });

  const dialogs = (
    <>
      {dialog && dialog.kind !== "delete" && (
        <TermDialog
          term={dialog.kind === "edit" ? dialog.term : undefined}
          item={item}
          vendor={vendor}
          onClose={close}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("term.delete.title", { name: other(dialog.term) })}
          action={t("delete")}
          danger
          onConfirm={async () => {
            const { id, version } = dialog.term;
            const params = {
              path: { term_id: id },
              header: { "if-match": `"${version}"` },
            };
            await send(api.DELETE("/api/v1/purchase-terms/{term_id}", { params }));
            close();
          }}
          onClose={close}
        >
          {t("term.delete.text")}
        </ConfirmDialog>
      )}
    </>
  );
  return { header, columns, dialogs };
}
