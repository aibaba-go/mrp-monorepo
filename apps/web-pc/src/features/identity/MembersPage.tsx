import { call } from "@mrp/api-client";
import { PageHeader, QueryView, StatusTag } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Table } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { roleName } from "./roleName";

/** PG-IAM-05 */
export function MembersPage() {
  const t = useT();
  const { api, key } = useCompany();
  const members = useQuery({
    queryKey: key("members"),
    queryFn: () => call(api.GET("/api/v1/members")),
  });
  return (
    <>
      <PageHeader title={t("members")} />
      <QueryView query={members}>
        {(rows) => (
          <Table
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("name"), dataIndex: "name" },
              { title: t("email"), dataIndex: "email" },
              { title: t("role"), render: (_, row) => roleName(t, row.role) },
              {
                title: t("status"),
                render: (_, { status }) => (
                  <StatusTag tone={status === "active" ? "success" : "neutral"}>
                    {t(`status.${status}`)}
                  </StatusTag>
                ),
              },
            ]}
          />
        )}
      </QueryView>
    </>
  );
}
