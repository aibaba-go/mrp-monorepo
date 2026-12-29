import { call, type components } from "@mrp/api-client";
import { DecimalField, FormDialog, PageHeader, QueryView, useDecimal, useDialog } from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";

type Rate = components["schemas"]["ExchangeRate"];

/** What foreign currencies are worth (FR-CST-06). */
export function RatesPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const decimal = useDecimal();
  const queryClient = useQueryClient();
  const { dialog, open, close } = useDialog<Rate>();
  const rates = useQuery({
    queryKey: key("exchange-rates"),
    queryFn: () => call(api.GET("/api/v1/exchange-rates")),
  });
  const save = async ({ currency }: Rate, text = "") => {
    const params = { path: { currency } };
    const body = { rate: text.trim() || null };
    const now = await call(api.PUT("/api/v1/exchange-rates/{currency}", { params, body }));
    queryClient.setQueryData(key("exchange-rates"), now);
    // the best terms and the estimates depend on them
    for (const name of ["purchase-terms", "costs"])
      void queryClient.invalidateQueries({ queryKey: key(name) });
    close();
  };
  return (
    <>
      <PageHeader title={t("rates")} />
      <Typography.Paragraph type="secondary">{t("rates.hint")}</Typography.Paragraph>
      <QueryView query={rates}>
        {(rows) => (
          <Table<Rate>
            rowKey="currency"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("vendor.currency"), dataIndex: "currency" },
              {
                title: t("rates.rate"),
                align: "right",
                render: (_, { currency, rate }) =>
                  rate == null ? "–" : `1 ${currency} = ${decimal(rate, 2)} THB`,
              },
              {
                title: t("actions"),
                render: (_, row) =>
                  can("costs:update") && (
                    <Button
                      size="small"
                      aria-label={`${t("edit")}: ${row.currency}`}
                      onClick={() => open(row)}
                    >
                      {t("edit")}
                    </Button>
                  ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && (
        <FormDialog<{ rate?: string }>
          title={t("rates.edit", { currency: dialog.currency })}
          action={t("rates.save")}
          initialValues={{ rate: dialog.rate ?? "" }}
          submit={({ rate }) => save(dialog, rate)}
          onClose={close}
        >
          <DecimalField
            name="rate"
            label={`1 ${dialog.currency} =`}
            unit="THB"
            decimals={6}
            extra={t("rates.empty")}
          />
        </FormDialog>
      )}
    </>
  );
}
