import { call } from "@mrp/api-client";
import { QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Space, Table, Typography } from "antd";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { nameOf, type RecipeInList } from "./fields";
import "./recipes.css";

interface ShownItem {
  id: string;
  source: string;
  deleted: boolean;
}

/** On the page of an item: how it is made, and in which BOMs it is a part. */
export function RecipesOfItem({ item }: { item: ShownItem }) {
  const t = useT();
  const { can, path } = useCompany();
  const navigate = useNavigate();
  const made = item.source === "made" && !item.deleted;
  const add = (kind: "boms" | "routings") =>
    made &&
    can(`${kind}:create`) && (
      <Button key={kind} onClick={() => void navigate(path(`/${kind}/new?item=${item.id}`))}>
        {t(kind === "boms" ? "bom.new" : "routing.new")}
      </Button>
    );
  return (
    <>
      {can("boms:read") && <Recipes kind="boms" item={item} made={made} add={add("boms")} />}
      {can("routings:read") && (
        <Recipes kind="routings" item={item} made={made} add={add("routings")} />
      )}
      {can("boms:read") && <UsedIn item={item} />}
    </>
  );
}

function Recipes(props: {
  kind: "boms" | "routings";
  item: ShownItem;
  made: boolean;
  add: ReactNode;
}) {
  const { kind, item, made, add } = props;
  const t = useT();
  const { api, key, path } = useCompany();
  const query = { item_id: item.id, page_size: 50 };
  const recipes = useQuery({
    queryKey: key(kind, "list", "of", item.id),
    queryFn: () =>
      kind === "boms"
        ? call(api.GET("/api/v1/boms", { params: { query } }))
        : call(api.GET("/api/v1/routings", { params: { query } })),
  });
  // one that is bought may have been made before
  if (!made && !recipes.data?.total) return null;
  return (
    <section className="recipe-section" aria-label={t(kind)}>
      <div className="recipe-section__header">
        <Typography.Title level={2}>{t(kind)}</Typography.Title>
        <Space>{add}</Space>
      </div>
      <QueryView query={recipes}>
        {({ items }) => (
          <Table<RecipeInList>
            rowKey="id"
            size="small"
            dataSource={items}
            pagination={false}
            locale={{ emptyText: t(`${kind}.empty`) }}
            columns={[
              { title: t("item.code"), dataIndex: "code" },
              {
                title: t("name"),
                render: (_, recipe) => (
                  <Link to={path(`/${kind}/${recipe.id}`)}>{nameOf(recipe)}</Link>
                ),
              },
              {
                title: t(kind === "boms" ? "bom.count" : "routing.operations"),
                dataIndex: "parts",
                align: "right",
              },
              { title: t("recipe.version"), dataIndex: "revision", align: "right" },
            ]}
          />
        )}
      </QueryView>
    </section>
  );
}

const SHOWN = 10;

function UsedIn({ item }: { item: ShownItem }) {
  const t = useT();
  const { api, key, path } = useCompany();
  const query = { part_id: item.id, page_size: SHOWN };
  const { data } = useQuery({
    queryKey: key("boms", "list", "with", item.id),
    queryFn: () => call(api.GET("/api/v1/boms", { params: { query } })),
  });
  if (!data?.total) return null;
  return (
    <section className="recipe-section" aria-label={t("boms.usedIn")}>
      <Typography.Title level={2}>{t("boms.usedIn")}</Typography.Title>
      <Space size={[16, 4]} wrap>
        {data.items.map((bom) => (
          <Link key={bom.id} to={path(`/boms/${bom.id}`)}>
            {bom.code} {nameOf(bom)}
          </Link>
        ))}
        {data.total > SHOWN && (
          <Link to={path(`/boms?part=${item.id}`)}>{t("boms.usedIn.all", { n: data.total })}</Link>
        )}
      </Space>
    </section>
  );
}
