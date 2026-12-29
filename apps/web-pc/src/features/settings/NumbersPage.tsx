import { call, type components } from "@mrp/api-client";
import { FormDialog, PageHeader, QueryView, useDialog, useSend } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Form, Input, Table, Typography } from "antd";

import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";

type Series = components["schemas"]["NumberSeries"];
type Values = Record<"prefix" | "width" | "next_number", string>;

/** PG-SET-02: how the numbers of new records look (FR-SET-12). */
export function NumbersPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const { dialog, open, close } = useDialog<Series>();
  const send = useSend(key("number-series"));
  const query = useQuery({
    queryKey: key("number-series"),
    queryFn: () => call(api.GET("/api/v1/number-series")),
  });
  const kindOf = ({ kind }: Series) => t(`numbers.${kind}` as TextKey);

  const save = async (series: Series, values: Values) => {
    // Only what was changed: records may have taken numbers since the page was opened.
    const wanted = {
      prefix: values.prefix.trim(),
      width: Number(values.width),
      next_number: Number(values.next_number),
    };
    const body = Object.fromEntries(
      Object.entries(wanted).filter(([name, value]) => value !== series[name as keyof Series]),
    );
    const params = { path: { kind: series.kind } };
    await send(api.PATCH("/api/v1/number-series/{kind}", { params, body }));
    close();
  };
  const integer = { pattern: /^\s*0*[1-9][0-9]{0,11}\s*$/, message: t("numbers.integer") };
  return (
    <>
      <PageHeader title={t("numbers")} />
      <QueryView query={query}>
        {(rows) => (
          <Table<Series>
            rowKey="kind"
            dataSource={rows}
            pagination={false}
            columns={[
              { title: t("numbers.kind"), render: (_, row) => kindOf(row) },
              { title: t("numbers.example"), dataIndex: "example" },
              { title: t("numbers.prefix"), dataIndex: "prefix" },
              { title: t("numbers.width"), dataIndex: "width" },
              {
                title: t("actions"),
                render: (_, row) =>
                  can("settings:update") && (
                    <Button
                      size="small"
                      aria-label={`${t("numbers.edit")}: ${kindOf(row)}`}
                      onClick={() => open(row)}
                    >
                      {t("numbers.edit")}
                    </Button>
                  ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog && (
        <FormDialog<Values>
          title={t("numbers.edit.title", { kind: kindOf(dialog) })}
          action={t("numbers.save")}
          initialValues={{
            prefix: dialog.prefix,
            width: String(dialog.width),
            next_number: String(dialog.next_number),
          }}
          submit={(values) => save(dialog, values)}
          onClose={close}
        >
          <Typography.Paragraph type="secondary">{t("numbers.kept")}</Typography.Paragraph>
          <Form.Item name="prefix" label={t("numbers.prefix")}>
            <Input autoComplete="off" maxLength={10} />
          </Form.Item>
          <Form.Item
            name="width"
            label={t("numbers.width")}
            validateTrigger="onSubmit"
            rules={[{ pattern: /^\s*([1-9]|1[0-2])\s*$/, message: t("numbers.width.wrong") }]}
          >
            <Input autoComplete="off" inputMode="numeric" />
          </Form.Item>
          <Form.Item
            name="next_number"
            label={t("numbers.next")}
            validateTrigger="onSubmit"
            rules={[integer]}
          >
            <Input autoComplete="off" inputMode="numeric" />
          </Form.Item>
        </FormDialog>
      )}
    </>
  );
}
