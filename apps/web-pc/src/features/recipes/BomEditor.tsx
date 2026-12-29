import { call, type components } from "@mrp/api-client";
import { DecimalField } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Form, Input, Select } from "antd";
import { memo, useCallback, useMemo, useState } from "react";
import { useNavigate } from "react-router";

import { RecordField } from "../../components/fields";
import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import { CostEstimate } from "../costing";
import { BomTree } from "./BomTree";
import {
  bomValues,
  cleanBom,
  EMPTY_HEAD,
  HEAD_FIELDS,
  linesOf,
  nameOf,
  NEW_LINE,
  RECIPE_FIELDS,
  type Bom,
  type BomValues,
  type Item,
} from "./fields";
import { HeadFields, NotesField } from "./HeadFields";
import { LineTable } from "./LineTable";
import { useFindItems } from "./queries";
import { RowTools } from "./RowTools";
import { Versions } from "./Versions";
import "./recipes.css";

type Schemas = components["schemas"];
/** What a line shows of its item. */
interface Part {
  id: string;
  code: string;
  name: string;
  unit_name: string;
}

const params = ({ id, version }: EditedRecord) => ({
  path: { bom_id: id },
  header: { "if-match": `"${version}"` },
});
const partsOf = (lines: Schemas["PastLine"][] | Bom["lines"]): [string, Part][] =>
  lines.map(({ item_id: id, item_code: code, item_name: name, unit_name }) => [
    id,
    { id, code, name, unit_name },
  ]);

/** PG-MFD-07: a BOM, or a new one, which may begin as a copy of `original` or for an item. */
export function BomEditor(props: { bom?: Bom; original?: Bom; item?: Item }) {
  const { original, item } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const [product, setProduct] = useState<{ id: string; code: string; name: string } | undefined>(
    item,
  );
  const [chosen, setChosen] = useState<[string, Part][]>(() => partsOf(original?.lines ?? []));
  const editor = useRecordEditor<Bom, BomValues>({
    record: props.bom,
    initial: () => ({
      ...EMPTY_HEAD,
      item_id: item?.id,
      routing_ids: [],
      lines: original ? linesOf(original.lines) : [NEW_LINE],
    }),
    valuesOf: bomValues,
    clean: cleanBom,
    list: "boms",
    saved: t("bom.saved"),
    requests: {
      read: (id) => call(api.GET("/api/v1/boms/{bom_id}", { params: { path: { bom_id: id } } })),
      create: (values, submissionKey) => {
        const cleaned = { ...cleanBom(values), item_id: values.item_id };
        const filled = Object.entries(cleaned).filter(([, value]) => value != null);
        const body = Object.fromEntries(filled) as unknown as Schemas["NewBom"];
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/boms", { params: { header }, body }));
      },
      change: (bom, body) =>
        call(api.PATCH("/api/v1/boms/{bom_id}", { params: params(bom), body })),
      remove: (bom) => call(api.DELETE("/api/v1/boms/{bom_id}", { params: params(bom) })),
      restore: (bom) =>
        call(api.POST("/api/v1/boms/{bom_id}/restore", { params: params(bom) })),
    },
  });
  const { base, form, changed, editable } = editor;
  const productId = base?.item_id ?? product?.id;
  const routings = useQuery({
    queryKey: key("routings", "list", "of", productId ?? ""),
    queryFn: () => {
      const query = { item_id: productId, page_size: 200 };
      return call(api.GET("/api/v1/routings", { params: { query } }));
    },
    enabled: Boolean(productId) && can("routings:read"),
  });
  const choices = [
    ...(routings.data?.items ?? []).map((r) => ({ value: r.id, label: `${r.code} ${nameOf(r)}` })),
    // also for people who may not see routings
    ...(base?.routings ?? [])
      .filter(({ id }) => !routings.data?.items.some((r) => r.id === id))
      .map(({ id, code, name }) => ({ value: id, label: `${code} ${name}` })),
  ];
  // with the parts that somebody else has added meanwhile
  const parts = useMemo(() => new Map([...chosen, ...partsOf(base?.lines ?? [])]), [chosen, base]);
  const addPart = useCallback(
    (part: Part) => setChosen((before) => [...before, [part.id, part]]),
    [],
  );

  const words = (field: string, value: unknown, theirs: Bom) => {
    if (field === "lines")
      return <LineTable lines={value as Bom["lines"]} parts={new Map([...parts, ...partsOf(theirs.lines)])} />;
    if (field === "routing_ids") {
      const names = (value as string[]).map(
        (id) =>
          choices.find((choice) => choice.value === id)?.label ??
          theirs.routings.find((r) => r.id === id)?.code,
      );
      return names.join(", ") || "–";
    }
    return (value as string) || "–";
  };
  return (
    <>
      <RecordPage
        editor={editor}
        texts="bom"
        nameOf={nameOf}
        actions={
          can("boms:create") && (
            <Button onClick={() => void navigate(path(`/boms/new?copy=${base!.id}`))}>
              {t("item.copy")}
            </Button>
          )
        }
        field={(name, value, theirs) => ({
          label: t({ ...HEAD_FIELDS, ...RECIPE_FIELDS }[name as keyof typeof HEAD_FIELDS]),
          text: words(name, value, theirs),
        })}
      >
        <HeadFields
          base={base}
          product={product}
          onProduct={(chosen) => {
            setProduct(chosen);
            form.setFieldsValue({ routing_ids: [] }); // they belong to another product
          }}
        />
        <LineFields parts={parts} editable={editable} onPart={addPart} />
        {(choices.length > 0 || base) && (
          <Form.Item name="routing_ids" label={t("bom.routings")} extra={t("bom.routings.hint")}>
            <Select mode="multiple" optionFilterProp="label" options={choices} />
          </Form.Item>
        )}
        <NotesField />
      </RecordPage>
      {base && !base.deleted && can("costs:read") && <CostEstimate bom={base} unsaved={changed} />}
      {base && <BomTree key={`${base.id} ${base.version}`} bom={base} />}
      {base && (
        <Versions<Schemas["BomVersion"]>
          revision={base.revision}
          queryKey={key("boms", "versions", base.id)}
          list={() =>
            call(
              api.GET("/api/v1/boms/{bom_id}/versions", { params: { path: { bom_id: base.id } } }),
            )
          }
          read={(number) => {
            const address = { bom_id: base.id, number };
            return call(
              api.GET("/api/v1/boms/{bom_id}/versions/{number}", { params: { path: address } }),
            );
          }}
          show={(version) => (
            <>
              <LineTable lines={version.lines} parts={new Map(partsOf(version.lines))} />
              {version.routings.length > 0 && (
                <p>
                  {t("bom.routings")}:{" "}
                  {version.routings.map(({ code, name }) => `${code} ${name}`).join(", ")}
                </p>
              )}
            </>
          )}
          restore={
            editable &&
            ((version) => {
              const old = {
                lines: linesOf(version.lines).map((line, index) => ({
                  ...line,
                  unit_name: version.lines[index]!.unit_name,
                })),
                routing_ids: version.routings.map(({ id }) => id),
              };
              const mine = cleanBom(old);
              return editor.orConflict(mine, () => editor.patch(base, mine));
            })
          }
          unsaved={changed}
        />
      )}
    </>
  );
}

/** Not drawn again with the page: there may be hundreds of lines. */
const LineFields = memo(function LineFields(props: {
  parts: Map<string, Part>;
  editable: boolean;
  onPart: (part: Part) => void;
}) {
  const { parts, editable, onPart } = props;
  const t = useT();
  return (
    <Form.Item label={t("bom.parts")}>
      <Form.List
        name="lines"
        rules={[
          {
            validator: (_, lines?: unknown[]) =>
              lines?.length ? Promise.resolve() : Promise.reject(new Error(t("bom.noParts"))),
          },
        ]}
      >
        {(fields, { add, remove, move }, { errors }) => (
          <>
            {fields.length > 0 && (
              <div className="recipe-line recipe-line--bom recipe-line__head" aria-hidden="true">
                <span>#</span>
                <span>{t("bom.part")}</span>
                <span>{t("bom.quantity")}</span>
                <span>{t("item.unit")}</span>
                <span>{t("item.notes")}</span>
              </div>
            )}
            {fields.map(({ key, name: index }) => (
              <div key={key} className="recipe-line recipe-line--bom">
                <span className="recipe-line__number">{index + 1}</span>
                <PartFields index={index} parts={parts} onPart={onPart} />
                {editable && (
                  <RowTools index={index} count={fields.length} move={move} remove={remove} />
                )}
              </div>
            ))}
            <Form.ErrorList errors={errors} />
            {editable && fields.length < 500 && (
              <Button type="dashed" onClick={() => add(NEW_LINE)}>
                {t("bom.addPart")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
});

function PartFields(props: {
  index: number;
  parts: Map<string, Part>;
  onPart: (part: Part) => void;
}) {
  const { index, parts, onPart } = props;
  const n = index + 1;
  const t = useT();
  const { key } = useCompany();
  const form = Form.useFormInstance<BomValues>();
  const units = useUnits();
  const findItems = useFindItems();
  const itemId = Form.useWatch(["lines", index, "item_id"], form) as string | undefined;
  const part = parts.get(itemId ?? "");
  const unit = units.data?.find(({ name }) => name === part?.unit_name);
  const own = Form.useWatch(["lines", index, "sub_unit"], form) as string | undefined;
  const names = new Set([...(unit?.conversions.map(({ name }) => name) ?? []), ...(own ? [own] : [])]);
  return (
    <>
      <RecordField<Item>
        name={[index, "item_id"]}
        label={`${t("bom.part")} ${n}`}
        hideLabel
        queryKey={key("items", "any")}
        find={findItems}
        record={part}
        onChosen={(chosen) => {
          onPart(chosen);
          if (chosen.unit_name !== part?.unit_name)
            form.setFieldValue(["lines", index, "sub_unit"], "");
        }}
      />
      <DecimalField
        name={[index, "quantity"]}
        label={`${t("bom.quantity")} ${n}`}
        hideLabel
        required="positive"
      />
      {names.size > 0 ? (
        <Form.Item name={[index, "sub_unit"]}>
          <Select
            aria-label={`${t("item.unit")} ${n}`}
            options={[
              { value: "", label: part?.unit_name ?? "–" },
              ...[...names].map((name) => ({ value: name, label: name })),
            ]}
          />
        </Form.Item>
      ) : (
        <span>
          {part?.unit_name ?? "–"}
          <Form.Item name={[index, "sub_unit"]} hidden>
            <Input />
          </Form.Item>
        </span>
      )}
      <Form.Item name={[index, "notes"]}>
        <Input aria-label={`${t("item.notes")} ${n}`} autoComplete="off" maxLength={500} />
      </Form.Item>
    </>
  );
}
