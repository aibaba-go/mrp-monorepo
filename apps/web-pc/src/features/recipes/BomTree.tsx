import { call, type components } from "@mrp/api-client";
import { DecimalField, QueryView, useDecimal } from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Button, Form, Table, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Bom } from "./fields";

interface Row extends Omit<components["schemas"]["TreeRow"], "level"> {
  children?: Row[];
}

/** The rows come from the top to the bottom, each after the one it belongs to. */
function nested(rows: components["schemas"]["TreeRow"][]): Row[] {
  const top: Row[] = [];
  const open: Row[] = []; // the way from the top to the last row
  for (const { level, ...values } of rows) {
    const row: Row = values;
    open.length = level - 1;
    const above = open[level - 2];
    if (above) (above.children ??= []).push(row);
    else top.push(row);
    open.push(row);
  }
  return top;
}

/** All levels for a quantity (FR-MFD-10), folded below the first. */
export function BomTree({ bom }: { bom: Bom }) {
  const t = useT();
  const { api, key, path } = useCompany();
  const decimal = useDecimal();
  const [quantity, setQuantity] = useState("1");
  const tree = useQuery({
    queryKey: key("boms", "tree", bom.id, quantity),
    queryFn: () => {
      const params = { path: { bom_id: bom.id }, query: { quantity } };
      return call(api.GET("/api/v1/boms/{bom_id}/tree", { params }));
    },
    placeholderData: keepPreviousData,
  });
  return (
    <section className="recipe-section" aria-label={t("bom.tree")}>
      <Typography.Title level={2}>{t("bom.tree")}</Typography.Title>
      <Form<{ pieces: string }>
        name="tree"
        layout="inline"
        requiredMark={false}
        initialValues={{ pieces: quantity }}
        onFinish={({ pieces }) => setQuantity(pieces.trim())}
      >
        <DecimalField name="pieces" label={t("bom.tree.pieces")} required="positive" />
        <Button htmlType="submit">{t("bom.tree.show")}</Button>
      </Form>
      <QueryView query={tree}>
        {({ rows, more }) => (
          <>
            {more && <Alert type="info" showIcon message={t("bom.tree.more")} />}
            <Table<Row>
              rowKey="number"
              size="small"
              loading={tree.isPlaceholderData}
              dataSource={nested(rows)}
              pagination={false}
              columns={[
                {
                  title: t("bom.part"),
                  render: (_, row) => (
                    <Link to={path(`/items/${row.item_id}`)}>
                      {row.item_code} {row.item_name}
                    </Link>
                  ),
                },
                { title: t("item.source"), render: (_, row) => t(`item.source.${row.source}`) },
                {
                  title: t("bom.tree.needed"),
                  align: "right",
                  render: (_, row) => `${decimal(row.quantity)} ${row.unit_name}`,
                },
                {
                  title: t("log.kind.bom"),
                  render: (_, row) =>
                    row.bom_id ? <Link to={path(`/boms/${row.bom_id}`)}>{row.bom_code}</Link> : "–",
                },
              ]}
            />
          </>
        )}
      </QueryView>
    </section>
  );
}
