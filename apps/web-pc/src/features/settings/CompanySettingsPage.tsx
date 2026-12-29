import { call, type components } from "@mrp/api-client";
import { PageHeader, QueryView, useDialog, useSend } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Descriptions, Typography } from "antd";

import { PercentField, WholeField } from "../../components/fields";
import { plainNumber } from "../../components/quantities";
import { RecordDialog } from "../../components/RecordDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";

type Settings = components["schemas"]["CompanySettings"] & { id: string };
type Values = Record<"tax_rate" | "quotation_days", string>;

const valuesOf = ({ tax_rate, quotation_days }: Settings): Values => ({
  tax_rate,
  quotation_days: String(quotation_days),
});

/** PG-SET-04: what new documents begin with (FR-SET-13). */
export function CompanySettingsPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const { dialog, open, close } = useDialog<Settings>();
  const send = useSend(key("company-settings"));
  const read = async (): Promise<Settings> => ({
    ...(await call(api.GET("/api/v1/company-settings"))),
    id: "company",
  });
  const query = useQuery({ queryKey: key("company-settings"), queryFn: read });
  return (
    <>
      <PageHeader
        title={t("companySettings")}
        actions={
          can("settings:update") &&
          query.data && <Button onClick={() => open(query.data)}>{t("edit")}</Button>
        }
      />
      <Typography.Paragraph type="secondary">{t("companySettings.hint")}</Typography.Paragraph>
      <QueryView query={query}>
        {(settings) => (
          <Descriptions
            column={1}
            items={[
              {
                key: "tax",
                label: t("companySettings.taxRate"),
                children: `${settings.tax_rate} %`,
              },
              {
                key: "days",
                label: t("companySettings.quotationDays"),
                children: `${settings.quotation_days} ${t("days")}`,
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && (
        <RecordDialog<Settings, Values>
          title={t("companySettings")}
          action={t("companySettings.save")}
          record={dialog}
          valuesOf={valuesOf}
          clean={({ tax_rate, quotation_days }) => ({
            tax_rate: plainNumber(tax_rate) || "0",
            quotation_days: String(Number(quotation_days)),
          })}
          create={() => Promise.reject(new Error("they are always there"))}
          change={({ version }, { tax_rate, quotation_days }) => {
            const params = { header: { "if-match": `"${version}"` } };
            const body = {
              ...(tax_rate !== undefined && { tax_rate }),
              ...(quotation_days !== undefined && { quotation_days: Number(quotation_days) }),
            };
            return send(api.PATCH("/api/v1/company-settings", { params, body }));
          }}
          read={async () => [await read()]}
          fields={{
            tax_rate: { label: t("companySettings.taxRate"), show: (value) => `${value} %` },
            quotation_days: { label: t("companySettings.quotationDays"), show: (value) => value },
          }}
          onClose={close}
        >
          <PercentField name="tax_rate" label={t("companySettings.taxRate")} />
          <WholeField
            name="quotation_days"
            label={t("companySettings.quotationDays")}
            least={1}
            most={365}
            unit={t("days")}
            required
          />
        </RecordDialog>
      )}
    </>
  );
}
