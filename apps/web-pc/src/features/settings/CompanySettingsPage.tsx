import { call } from "@mrp/api-client";
import { PageHeader, QueryView, useDialog, useSend } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Descriptions, Space, Typography } from "antd";
import type { ReactNode } from "react";

import { PercentField, WholeField } from "../../components/fields";
import { plainNumber } from "../../components/quantities";
import { RecordDialog } from "../../components/RecordDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CompanyDetails, CompanyDetailsDialog, type Settings } from "./CompanyDetails";

type Values = Record<"tax_rate" | "quotation_days", string>;

const valuesOf = ({ tax_rate, quotation_days }: Settings): Values => ({
  tax_rate,
  quotation_days: String(quotation_days),
});

/** PG-SET-04: what new documents begin with (FR-SET-13). */
export function CompanySettingsPage() {
  const t = useT();
  const { api, key } = useCompany();
  const { dialog, open, close } = useDialog<{ kind: "details" | "defaults"; settings: Settings }>();
  const send = useSend(key("company-settings"));
  const read = async (): Promise<Settings> => ({
    ...(await call(api.GET("/api/v1/company-settings"))),
    id: "company",
  });
  const query = useQuery({ queryKey: key("company-settings"), queryFn: read });
  return (
    <>
      <PageHeader title={t("companySettings")} />
      <QueryView query={query}>
        {(settings) => (
          <>
            <Section
              title={t("companySettings.details")}
              hint={t("companySettings.details.hint")}
              onEdit={() => open({ kind: "details", settings })}
            >
              <CompanyDetails settings={settings} />
            </Section>
            <Section
              title={t("companySettings.defaults")}
              hint={t("companySettings.hint")}
              onEdit={() => open({ kind: "defaults", settings })}
            >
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
            </Section>
          </>
        )}
      </QueryView>
      {dialog?.kind === "details" && (
        <CompanyDetailsDialog settings={dialog.settings} read={read} onClose={close} />
      )}
      {dialog?.kind === "defaults" && (
        <RecordDialog<Settings, Values>
          title={t("companySettings.defaults")}
          action={t("companySettings.save")}
          record={dialog.settings}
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

function Section(props: { title: string; hint: string; onEdit: () => void; children: ReactNode }) {
  const { title, hint, onEdit, children } = props;
  const t = useT();
  const { can } = useCompany();
  return (
    <section aria-label={title} style={{ marginBottom: 32 }}>
      <Space align="center">
        <Typography.Title level={2} style={{ margin: 0, fontSize: 18 }}>
          {title}
        </Typography.Title>
        {can("settings:update") && (
          <Button size="small" aria-label={`${t("edit")}: ${title}`} onClick={onEdit}>
            {t("edit")}
          </Button>
        )}
      </Space>
      <Typography.Paragraph type="secondary">{hint}</Typography.Paragraph>
      {children}
    </section>
  );
}
