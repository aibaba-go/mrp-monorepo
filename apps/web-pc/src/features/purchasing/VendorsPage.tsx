import { call, type components } from "@mrp/api-client";
import { DataList, ListFilters, PageHeader, SearchField, StatusTag, useListState } from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space } from "antd";
import { Link, useNavigate } from "react-router";

import { ImportButton } from "../../components/ImportButton";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";

type Vendor = components["schemas"]["VendorSummary"];

const FILTERS = ["q", "state"] as const;

/** PG-PUR-05 (FR-VEN-04). */
export function VendorsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const query = {
    page: state.page,
    q: filters.q,
    sort: ["code", "name"].includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    deleted: filters.state === "deleted" || undefined,
  };
  const vendors = useQuery({
    queryKey: key("vendors", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/vendors", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("vendors")}
        actions={
          <Space wrap>
            <ImportButton kind="vendors" />
            <ImportButton kind="purchase-terms" text="import.terms.short" />
            {can("vendors:create") && (
              <Button type="primary" onClick={() => void navigate(path("/vendors/new"))}>
                {t("vendor.new")}
              </Button>
            )}
          </Space>
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("vendors.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t("vendor.state.deleted") }]}
        />
      </ListFilters>
      <DataList<Vendor>
        query={vendors}
        state={state}
        empty={t("vendors.empty")}
        columns={[
          { key: "code", title: t("vendor.code"), dataIndex: "code", sorter: true },
          {
            key: "name",
            title: t("vendor.name"),
            sorter: true,
            render: (_, vendor) => (
              <Space size={8} wrap>
                <Link to={path(`/vendors/${vendor.id}`)}>{vendor.name}</Link>
                {vendor.other_name}
                {vendor.deleted && (
                  <StatusTag tone="neutral">{t("vendor.state.deleted")}</StatusTag>
                )}
              </Space>
            ),
          },
          { title: t("vendor.phone"), render: (_, { phone }) => phone ?? "–" },
          { title: t("email"), render: (_, { email }) => email ?? "–" },
          { title: t("vendor.currency"), dataIndex: "currency" },
        ]}
      />
    </>
  );
}
