import { call } from "@mrp/api-client";
import { DecimalField, ErrorAlert, FormDialog, useSend } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Form, Table } from "antd";
import { useEffect } from "react";

import { RecordField } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { nameOf, type RecipeInList } from "./fields";
import { useFindItems } from "./queries";

interface Values {
  old_item_id: string;
  new_item_id: string;
  factor: string;
  bom_ids: string[];
}

/** Another part in many BOMs at once (FR-MFD-11). */
export function ReplaceDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  const { api, key } = useCompany();
  const { message } = App.useApp();
  const send = useSend(key("boms"));
  const findItems = useFindItems();
  const items = key("items", "any");
  return (
    <FormDialog<Values>
      title={t("bom.replace")}
      action={t("bom.replace.action")}
      initialValues={{ factor: "1", bom_ids: [] }}
      submit={async ({ factor, ...values }) => {
        const body = { ...values, factor: factor.trim() };
        const { boms } = await send(api.POST("/api/v1/boms/replace-part", { body }));
        void message.success(t("bom.replaced", { count: boms }));
        onClose();
      }}
      onClose={onClose}
    >
      <RecordField
        name="old_item_id"
        label={t("bom.replace.old")}
        queryKey={items}
        find={findItems}
      />
      <RecordField
        name="new_item_id"
        label={t("bom.replace.new")}
        queryKey={items}
        find={findItems}
      />
      <DecimalField
        name="factor"
        label={t("bom.replace.factor")}
        extra={t("bom.replace.factor.hint")}
        decimals={8}
        required="positive"
      />
      <BomsWithPart />
    </FormDialog>
  );
}

/** The BOMs that have the old part; all of them are ticked at first. */
function BomsWithPart() {
  const t = useT();
  const { api, key } = useCompany();
  const form = Form.useFormInstance<Values>();
  const part_id = Form.useWatch("old_item_id", form) as string | undefined;
  const query = { part_id, page_size: 200 };
  const boms = useQuery({
    queryKey: key("boms", "with", part_id ?? ""),
    queryFn: () => call(api.GET("/api/v1/boms", { params: { query } })),
    enabled: Boolean(part_id),
  });
  useEffect(() => {
    form.setFieldsValue({ bom_ids: boms.data?.items.map(({ id }) => id) ?? [] });
  }, [form, boms.data]);
  if (!part_id) return null;
  return (
    <>
      <ErrorAlert error={boms.error} />
      <Form.Item
        name="bom_ids"
        label={t("bom.replace.in")}
        extra={
          (boms.data?.total ?? 0) > 200 ? t("bom.replace.more", { count: 200 }) : undefined
        }
        validateTrigger="onSubmit"
        rules={[{ required: true, type: "array", min: 1, message: t("bom.replace.none") }]}
      >
        <BomTable boms={boms.data?.items} />
      </Form.Item>
    </>
  );
}

function BomTable(props: {
  boms?: RecipeInList[];
  value?: string[];
  onChange?: (ids: string[]) => void;
}) {
  const t = useT();
  return (
    <Table<RecipeInList>
      size="small"
      rowKey="id"
      loading={!props.boms}
      dataSource={props.boms}
      pagination={false}
      scroll={{ y: 240 }}
      locale={{ emptyText: t("bom.replace.unused") }}
      rowSelection={{
        selectedRowKeys: props.value,
        onChange: (keys) => props.onChange?.(keys.map(String)),
        getCheckboxProps: (bom) => ({ "aria-label": `${bom.code} ${nameOf(bom)}` }) as object,
      }}
      columns={[
        { title: t("item.code"), dataIndex: "code" },
        { title: t("name"), render: (_, bom) => nameOf(bom) },
      ]}
    />
  );
}
