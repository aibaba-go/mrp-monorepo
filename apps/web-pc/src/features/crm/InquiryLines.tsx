import { call } from "@mrp/api-client";
import { FormDialog, StatusTag, useSend, useSubmissionKey } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Form, Input, Select, Space } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { RecordSelect } from "../../components/fields";
import { areQuantities, isRepeated, MOST_QUANTITIES } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useGroups, useUnits } from "../items";
import type { InquiryLine, InquiryValues, LineValues } from "./inquiryFields";

/** What a line shows of its item. */
export interface LineItem {
  id: string;
  code: string;
  name: string;
  state: string;
  source: string;
  unit_id: string;
}
type WithItem = Pick<InquiryLine, "item_id" | "item_code" | "item_name" | "unit_id"> & {
  item_state?: string | null;
  item_source?: string | null;
};
export const itemsOf = (lines: WithItem[]): LineItem[] =>
  lines.flatMap(({ item_id, item_code, item_name, item_state, item_source, unit_id }) =>
    item_id
      ? [
          {
            ...{ id: item_id, code: item_code!, name: item_name!, unit_id },
            ...{ state: item_state!, source: item_source! },
          },
        ]
      : [],
  );

/** To the item, and to how it is made. */
export function ItemLinks({ item }: { item: LineItem }) {
  const t = useT();
  const { can, path } = useCompany();
  return (
    <Space size={[12, 4]} wrap className="inquiry-line__item">
      <Link to={path(`/items/${item.id}`)}>
        {item.code} {item.name}
      </Link>
      {item.state === "draft" && <StatusTag tone="warning">{t("item.state.draft")}</StatusTag>}
      {can("boms:read") && <Boms item={item} />}
    </Space>
  );
}

/** The unit that most products have; without it somebody has to choose. */
export const pieces = (units?: { id: string; name: string }[]) =>
  units?.find(({ name }) => name === "pcs")?.id;

/** What the customer wants, and the items that engineering has made of it (FR-INQ-02, 03). */
export function InquiryLineFields(props: {
  editable: boolean;
  /** Those that the lines have, or had before. */
  known: Map<string, LineItem>;
  onItem: (item: LineItem) => void;
  /** A field was filled by the page, not by typing. */
  onFilled: () => void;
}) {
  const { editable } = props;
  const t = useT();
  const units = useUnits();
  return (
    <Form.Item label={t("inquiry.lines")}>
      <Form.List name="lines">
        {(fields, { add, remove }, { errors }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <fieldset key={key} className="address">
                <legend>{t("inquiry.line.n", { n: index + 1 })}</legend>
                <OneLine
                  index={index}
                  editable={editable}
                  known={props.known}
                  units={units.data ?? []}
                  onItem={props.onItem}
                  onFilled={props.onFilled}
                />
                {editable && fields.length > 1 && (
                  <Button size="small" onClick={() => remove(index)}>
                    {t("inquiry.line.remove", { n: index + 1 })}
                  </Button>
                )}
              </fieldset>
            ))}
            <Form.ErrorList errors={errors} />
            {editable && fields.length < 100 && (
              <Button
                type="dashed"
                onClick={() =>
                  add({ requirement: "", unit_id: pieces(units.data), quantities: "" })
                }
              >
                {t("inquiry.line.add")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneLine(props: {
  index: number;
  editable: boolean;
  known: Map<string, LineItem>;
  units: { id: string; name: string }[];
  onItem: (item: LineItem) => void;
  onFilled: () => void;
}) {
  const { index, editable, known, units, onItem, onFilled } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const form = Form.useFormInstance<InquiryValues>();
  const itemId = Form.useWatch(["lines", index, "item_id"], form) as string | null | undefined;
  const item = itemId ? known.get(itemId) : undefined;
  const [drafting, setDrafting] = useState<LineValues>();

  const find = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  /** The unit of a line is that of its item. */
  const use = (chosen: LineItem) => {
    onItem(chosen);
    form.setFieldValue(["lines", index, "unit_id"], chosen.unit_id);
  };
  return (
    <>
      <Form.Item
        name={[index, "requirement"]}
        label={t("inquiry.requirement")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={2000} />
      </Form.Item>
      <div className="address__fields">
        <Form.Item
          name={[index, "quantities"]}
          label={t("inquiry.quantities")}
          extra={t("inquiry.quantities.hint")}
          validateTrigger="onSubmit"
          rules={[
            {
              validator: (_, text?: string) => {
                if (!areQuantities(text))
                  return Promise.reject(
                    new Error(t("cost.pieces.wrong", { most: MOST_QUANTITIES })),
                  );
                return isRepeated(text)
                  ? Promise.reject(new Error(t("inquiry.quantities.twice")))
                  : Promise.resolve();
              },
            },
          ]}
        >
          <Input autoComplete="off" />
        </Form.Item>
        <Form.Item
          name={[index, "unit_id"]}
          label={t("item.unit")}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("required") }]}
        >
          <Select
            options={units.map(({ id, name }) => ({ value: id, label: name }))}
            {...(itemId && { disabled: true })}
          />
        </Form.Item>
        <Form.Item name={[index, "item_id"]} label={t("log.kind.item")}>
          <RecordSelect
            queryKey={key("items", "any")}
            find={find}
            record={item}
            onChosen={use}
            allowClear
          />
        </Form.Item>
      </div>
      {item ? (
        <ItemLinks item={item} />
      ) : (
        editable &&
        can("items:create") && (
          <Space className="inquiry-line__item">
            <Button
              size="small"
              onClick={() => setDrafting(form.getFieldValue(["lines", index]) as LineValues)}
            >
              {t("inquiry.draft")}
            </Button>
          </Space>
        )
      )}
      {drafting && (
        <DraftDialog
          line={drafting}
          units={units}
          onMade={(made) => {
            use(made);
            form.setFieldValue(["lines", index, "item_id"], made.id);
            onFilled();
          }}
          onClose={() => setDrafting(undefined)}
        />
      )}
    </>
  );
}

/** How the item is made, and on those pages what it costs. */
function Boms({ item }: { item: LineItem }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const { data } = useQuery({
    queryKey: key("boms", "list", "of", item.id),
    queryFn: () =>
      call(api.GET("/api/v1/boms", { params: { query: { item_id: item.id, page_size: 50 } } })),
  });
  if (!data) return null;
  return (
    <>
      {data.items.map((bom) => (
        <Link key={bom.id} to={path(`/boms/${bom.id}`)}>
          {t("inquiry.bom", { code: bom.code })}
        </Link>
      ))}
      {data.total === 0 && item.source === "made" && can("boms:create") && (
        <Link to={path(`/boms/new?item=${item.id}`)}>{t("bom.new")}</Link>
      )}
    </>
  );
}

interface DraftValues {
  name: string;
  group_id: string;
  unit_id: string;
}

/** Makes an item that can be evaluated and quoted, but not yet ordered (FR-INQ-03). */
function DraftDialog(props: {
  line: LineValues;
  units: { id: string; name: string }[];
  onMade: (item: LineItem) => void;
  onClose: () => void;
}) {
  const { line, units, onMade, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const send = useSend(key("items"));
  const submissionKey = useSubmissionKey();
  const groups = useGroups();
  if (!groups.data) return null;
  return (
    <FormDialog<DraftValues>
      title={t("inquiry.draft")}
      action={t("inquiry.draft.make")}
      initialValues={{
        name: (line.requirement ?? "").trim().split("\n")[0]!.trim().slice(0, 200),
        group_id: groups.data[0]?.id,
        unit_id: line.unit_id,
      }}
      submit={async ({ name, group_id, unit_id }) => {
        const body = {
          ...{ name: name.trim(), group_id, unit_id },
          ...{ state: "draft" as const, source: "made" as const },
          ...{ is_stocked: true, is_sellable: true, separate_order: false },
        };
        const header = { "idempotency-key": submissionKey(body) };
        onMade(await send(api.POST("/api/v1/items", { params: { header }, body })));
        onClose();
      }}
      onClose={onClose}
    >
      <p>{t("inquiry.draft.text")}</p>
      <Form.Item
        name="name"
        label={t("name")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={200} />
      </Form.Item>
      <Form.Item name="group_id" label={t("item.group")}>
        <Select
          showSearch
          optionFilterProp="label"
          options={groups.data.map(({ id, name }) => ({ value: id, label: name }))}
        />
      </Form.Item>
      <Form.Item
        name="unit_id"
        label={t("item.unit")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Select options={units.map(({ id, name }) => ({ value: id, label: name }))} />
      </Form.Item>
    </FormDialog>
  );
}
