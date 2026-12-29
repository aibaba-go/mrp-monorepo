import { call } from "@mrp/api-client";
import {
  DataList,
  ListFilters,
  PageHeader,
  SearchField,
  StatusTag,
  useDialog,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space } from "antd";
import { Link, useNavigate } from "react-router";

import { RecordSelect } from "../../components/fields";
import { ImportButton } from "../../components/ImportButton";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { nameOf, type RecipeInList } from "./fields";
import { useFindItems, useItem } from "./queries";
import { ReplaceDialog } from "./ReplaceDialog";

const FILTERS = ["q", "part", "state"] as const;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** PG-MFD-06 (FR-MFD-17). */
export const BomsPage = () => <RecipeList kind="boms" />;
/** PG-MFD-04 */
export const RoutingsPage = () => <RecipeList kind="routings" />;

function RecipeList({ kind }: { kind: "boms" | "routings" }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const { dialog, open, close } = useDialog<"replace">();
  const isBom = kind === "boms";
  const one = isBom ? "bom" : "routing";
  const part_id = isBom && UUID.test(filters.part ?? "") ? filters.part : undefined;
  const part = useItem(part_id).data;
  const findItems = useFindItems();
  const query = {
    page: state.page,
    q: filters.q,
    sort: ["code", "name"].includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    deleted: filters.state === "deleted" || undefined,
  };
  const recipes = useQuery({
    queryKey: key(kind, "list", JSON.stringify({ ...query, part_id })),
    queryFn: () =>
      isBom
        ? call(api.GET("/api/v1/boms", { params: { query: { ...query, part_id } } }))
        : call(api.GET("/api/v1/routings", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t(kind)}
        actions={
          <Space wrap>
            {isBom && <ImportButton kind="boms" />}
            {isBom && can("boms:update") && (
              <Button onClick={() => open("replace")}>{t("bom.replace")}</Button>
            )}
            {can(`${kind}:create`) && (
              <Button type="primary" onClick={() => void navigate(path(`/${kind}/new`))}>
                {t(`${one}.new`)}
              </Button>
            )}
          </Space>
        }
      />
      <ListFilters state={state}>
        <SearchField label={t("recipes.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        {isBom && (
          <RecordSelect
            allowClear
            label={t("boms.part")}
            placeholder={t("boms.part")}
            queryKey={key("items", "any")}
            find={findItems}
            record={part}
            value={part_id}
            onChange={(id) => filter({ part: id })}
          />
        )}
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t(`${one}.state.deleted`) }]}
        />
      </ListFilters>
      <DataList<RecipeInList>
        query={recipes}
        state={state}
        empty={t(`${kind}.empty`)}
        columns={[
          { key: "code", title: t("item.code"), dataIndex: "code", sorter: true },
          {
            key: "name",
            title: t("name"),
            sorter: true,
            render: (_, recipe) => (
              <Space size={8} wrap>
                <Link to={path(`/${kind}/${recipe.id}`)}>{nameOf(recipe)}</Link>
                {recipe.deleted && (
                  <StatusTag tone="neutral">{t(`${one}.state.deleted`)}</StatusTag>
                )}
              </Space>
            ),
          },
          {
            title: t("recipe.product"),
            render: (_, recipe) => (
              <Link to={path(`/items/${recipe.item_id}`)}>
                {recipe.item_code} {recipe.item_name}
              </Link>
            ),
          },
          { title: t(isBom ? "bom.count" : "routing.operations"), dataIndex: "parts", align: "right" },
          { title: t("recipe.version"), dataIndex: "revision", align: "right" },
        ]}
      />
      {dialog && <ReplaceDialog onClose={close} />}
    </>
  );
}
