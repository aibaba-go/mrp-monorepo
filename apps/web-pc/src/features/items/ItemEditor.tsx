import { ApiError, call } from "@mrp/api-client";
import {
  ConfirmDialog,
  conflictIn,
  ConflictDialog,
  DecimalField,
  ErrorAlert,
  PageHeader,
  StatusTag,
  useDecimal,
  useDialog,
  useFormSubmit,
  useSubmissionKey,
  useSubmit,
  useUnsaved,
  type Difference,
} from "@mrp/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Checkbox, Form, Input, Select, Space } from "antd";
import { useRef, useState } from "react";
import { useNavigate } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  changesOf,
  CURRENCY,
  EMPTY,
  ITEM_FIELDS,
  newItem,
  valuesOf,
  type Group,
  type Item,
  type ItemChange,
  type Unit,
  type Values,
} from "./fields";
import "./ItemEditor.css";

type Dialog =
  | { kind: "delete" | "activate" }
  | { kind: "conflict"; error: ApiError; theirs: Item; mine: ItemChange };

/** An item, or a new one, which may begin as a copy of `original`. */
export function ItemEditor(props: {
  item?: Item;
  original?: Item;
  groups: Group[];
  units: Unit[];
}) {
  const { original, groups, units } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message } = App.useApp();
  const submissionKey = useSubmissionKey();
  const { dialog, open, close } = useDialog<Dialog>();

  // What the changes are based on; reading the item again must not change what is being typed.
  const [base, setBase] = useState(props.item);
  const [initial] = useState<Values>(() =>
    props.item
      ? valuesOf(props.item)
      : {
          ...EMPTY,
          // the only group there is needs no choice
          group_id: groups.length === 1 ? groups[0]!.id : undefined,
          ...(original && {
            ...valuesOf(original),
            code: "",
            barcode: "",
            draft: original.state === "draft",
          }),
        },
  );
  const [form] = Form.useForm<Values>();
  const [changed, setChanged] = useState(false);
  const unsaved = useUnsaved(changed);
  const source = Form.useWatch("source", form) ?? initial.source;
  const isStocked = Form.useWatch("is_stocked", form) ?? initial.is_stocked;
  const unitId = Form.useWatch("unit_id", form) ?? initial.unit_id;
  const unit = units.find(({ id }) => id === unitId)?.name;

  const editable = base ? !base.deleted && can("items:update") : true;
  const mayPrice = can("prices:update");
  /** All fields, also those that are not shown at the moment: they come back as they were. */
  const typed = () => form.getFieldsValue(true) as Values;
  const editedSince = (then: Values) => changesOf(typed(), then) as Partial<Values>;
  /** What was typed into an item that somebody has deleted: it may be restored. */
  const kept = useRef<Partial<Values>>({});

  /** After somebody has saved: the form shows it, except for what `mine` has. */
  const show = (saved: Item, mine: Partial<Values> = {}) => {
    setBase(saved);
    form.setFieldsValue({ ...valuesOf(saved), ...mine });
    setChanged(Object.keys(mine).length > 0);
    queryClient.setQueryData(key("items", "one", saved.id), saved);
    void queryClient.invalidateQueries({ queryKey: key("items", "list") });
  };
  const address = { item_id: base?.id ?? "" };
  const params = (version: number) => ({
    path: address,
    header: { "if-match": `"${version}"` },
  });
  const read = () => call(api.GET("/api/v1/items/{item_id}", { params: { path: address } }));
  /** Runs a change of an existing item; after a conflict it shows what the others saved. */
  const orConflict = async (mine: ItemChange, change: () => Promise<unknown>) => {
    try {
      await change();
    } catch (error) {
      const conflict = conflictIn(error);
      if (conflict) open({ kind: "conflict", error: conflict, theirs: await read(), mine });
      else {
        if (error instanceof ApiError && error.code === "record_deleted") {
          kept.current = editedSince(valuesOf(base!));
          setBase(await read());
        }
        throw error;
      }
    }
  };
  const patch = async (version: number, body: ItemChange) => {
    const sent = { ...typed() };
    const saved = await call(
      api.PATCH("/api/v1/items/{item_id}", { params: params(version), body }),
    );
    show(saved, editedSince(sent)); // somebody may type on while it is being saved
  };

  const save = useFormSubmit(form, async (values: Values) => {
    const said = () => void message.success(t("item.saved"));
    if (base) {
      const mine = changesOf(values, valuesOf(base));
      return orConflict(mine, async () => {
        await patch(base.version, mine);
        said();
      });
    }
    const body = newItem(values);
    const header = { "idempotency-key": submissionKey(body) };
    const created = await call(api.POST("/api/v1/items", { params: { header }, body }));
    void queryClient.invalidateQueries({ queryKey: key("items", "list") });
    unsaved.saved();
    said();
    void navigate(path(`/items/${created.id}`), { replace: true });
  });
  const remove = () =>
    orConflict({}, async () => {
      await call(api.DELETE("/api/v1/items/{item_id}", { params: params(base!.version) }));
      unsaved.saved();
      await queryClient.invalidateQueries({ queryKey: key("items", "list") });
      void navigate(path("/items"));
    });
  const restore = useSubmit(() =>
    orConflict({}, async () => {
      const restored = await call(
        api.POST("/api/v1/items/{item_id}/restore", { params: params(base!.version) }),
      );
      show(restored, kept.current);
      kept.current = {};
    }),
  );

  return (
    <>
      {unsaved.dialog}
      <PageHeader
        title={base ? `${base.code} ${base.name}` : t("item.new")}
        tag={
          base && (
            <>
              {base.state === "draft" && (
                <StatusTag tone="warning">{t("item.state.draft")}</StatusTag>
              )}
              {base.deleted && <StatusTag tone="neutral">{t("item.state.deleted")}</StatusTag>}
            </>
          )
        }
        actions={
          base &&
          !base.deleted && (
            <Space wrap>
              {base.state === "draft" && editable && (
                <Button
                  disabled={changed}
                  title={changed ? t("item.saveFirst") : undefined}
                  onClick={() => open({ kind: "activate" })}
                >
                  {t("item.activate")}
                </Button>
              )}
              {can("items:create") && (
                <Button onClick={() => void navigate(path(`/items/new?copy=${base.id}`))}>
                  {t("item.copy")}
                </Button>
              )}
              {can("items:delete") && (
                <Button danger onClick={() => open({ kind: "delete" })}>
                  {t("item.delete")}
                </Button>
              )}
            </Space>
          )
        }
      />
      {base?.deleted && (
        <Alert
          type="warning"
          showIcon
          message={t("item.deleted")}
          action={
            can("items:delete") && (
              <Button size="small" loading={restore.pending} onClick={() => void restore.run()}>
                {t("item.restore")}
              </Button>
            )
          }
          style={{ marginBottom: 16 }}
        />
      )}
      <ErrorAlert error={restore.error} />
      <Form
        className="item-form"
        name="item"
        form={form}
        layout="vertical"
        requiredMark={false}
        disabled={!editable}
        initialValues={initial}
        onValuesChange={() =>
          setChanged(!base || Object.keys(editedSince(valuesOf(base))).length > 0)
        }
        onFinish={(values) => void save.run(values)}
      >
        <ErrorAlert error={save.error} />
        <div className="item-form__columns">
          <div>
            <Form.Item
              name="name"
              label={t("item.name")}
              validateTrigger="onSubmit"
              rules={[{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoFocus={!base} autoComplete="off" maxLength={200} />
            </Form.Item>
            <Form.Item
              name="code"
              label={t("item.code")}
              extra={base ? undefined : t("item.code.hint")}
              validateTrigger="onSubmit"
              rules={base && [{ required: true, whitespace: true, message: t("required") }]}
            >
              <Input autoComplete="off" maxLength={60} />
            </Form.Item>
            <ChoiceField name="group_id" label={t("item.group")} choices={groups} />
            <ChoiceField name="unit_id" label={t("item.unit")} choices={units} />
            <Form.Item name="source" label={t("item.source")}>
              <Select
                options={(["made", "purchased"] as const).map((value) => ({
                  value,
                  label: t(`item.source.${value}`),
                }))}
              />
            </Form.Item>
            {!base && (
              <Form.Item name="draft" valuePropName="checked" extra={t("item.draft.hint")}>
                <Checkbox>{t("item.draft")}</Checkbox>
              </Form.Item>
            )}
          </div>
          <div>
            <Form.Item name="is_sellable" valuePropName="checked">
              <Checkbox>{t("item.isSellable")}</Checkbox>
            </Form.Item>
            {(base ? can("prices:read") : mayPrice) && (
              <DecimalField
                name="selling_price"
                label={t("item.price")}
                unit={unit ? `${CURRENCY} / ${unit}` : CURRENCY}
                disabled={!mayPrice}
              />
            )}
            <Form.Item name="is_stocked" valuePropName="checked">
              <Checkbox>{t("item.isStocked")}</Checkbox>
            </Form.Item>
            {isStocked && (
              <DecimalField
                name="reorder_point"
                label={t("item.reorderPoint")}
                extra={t("item.reorderPoint.hint")}
                unit={unit}
              />
            )}
            {source === "made" && (
              <>
                <DecimalField
                  name="min_production_quantity"
                  label={t("item.minProduction")}
                  unit={unit}
                />
                <Form.Item name="separate_order" valuePropName="checked">
                  <Checkbox>{t("item.separateOrder")}</Checkbox>
                </Form.Item>
              </>
            )}
            <Form.Item name="barcode" label={t("item.barcode")}>
              <Input autoComplete="off" maxLength={20} />
            </Form.Item>
          </div>
        </div>
        <Form.Item name="notes" label={t("item.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
        {editable && (
          <Button type="primary" htmlType="submit" loading={save.pending}>
            {t("item.save")}
          </Button>
        )}
      </Form>
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("item.delete.title", { name: base!.name })}
          action={t("item.delete")}
          danger
          onConfirm={remove}
          onClose={close}
        >
          {t("item.delete.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "activate" && (
        <ConfirmDialog
          title={t("item.active.title", { name: base!.name })}
          action={t("item.activate")}
          onConfirm={() =>
            orConflict({}, async () => {
              await patch(base!.version, { state: "active" });
              close();
            })
          }
          onClose={close}
        >
          {t("item.active.text")}
        </ConfirmDialog>
      )}
      {dialog?.kind === "conflict" && (
        <ItemConflict
          {...dialog}
          base={base!}
          groups={groups}
          units={units}
          onLoad={() => {
            show(dialog.theirs);
            close();
          }}
          onKeep={() =>
            orConflict(dialog.mine, async () => {
              await patch(dialog.theirs.version, dialog.mine);
              close();
            })
          }
          onClose={close}
        />
      )}
    </>
  );
}

function ChoiceField(props: {
  name: "group_id" | "unit_id";
  label: string;
  choices: { id: string; name: string }[];
}) {
  const t = useT();
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      validateTrigger="onSubmit"
      rules={[{ required: true, message: t("required") }]}
    >
      <Select
        showSearch
        optionFilterProp="label"
        options={props.choices.map(({ id, name }) => ({ value: id, label: name }))}
      />
    </Form.Item>
  );
}

/** What the others and I have changed, field by field (FR-COM-11). */
function ItemConflict(props: {
  error: ApiError;
  base: Item;
  theirs: Item;
  mine: ItemChange;
  groups: Group[];
  units: Unit[];
  onLoad: () => void;
  onKeep: () => Promise<unknown>;
  onClose: () => void;
}) {
  const { error, base, theirs, mine, groups, units, onLoad, onKeep, onClose } = props;
  const t = useT();
  const decimal = useDecimal();
  const words = (field: string, value: unknown): string => {
    if (value == null || value === "") return "–";
    if (typeof value === "boolean") return t(value ? "yes" : "no");
    const text = String(value);
    if (field === "source") return t(`item.source.${text as Item["source"]}`);
    if (field === "state") return t(`item.state.${text as Item["state"]}`);
    if (field === "group_id") return groups.find(({ id }) => id === text)?.name ?? theirs.group_name;
    if (field === "unit_id") return units.find(({ id }) => id === text)?.name ?? theirs.unit_name;
    if (field === "selling_price") return decimal(text, 2);
    return text;
  };
  const before = { ...valuesOf(base), state: base.state } as Record<string, unknown>;
  const now = { ...valuesOf(theirs), state: theirs.state } as Record<string, unknown>;
  const own = mine as Record<string, unknown>;
  const differences: Difference[] = Object.keys(before)
    .filter((field) => field in own || before[field] !== now[field])
    .map((field) => ({
      field: t(ITEM_FIELDS[field.replace("_id", "") as keyof typeof ITEM_FIELDS]),
      theirs: words(field, now[field]),
      mine: field in own ? words(field, own[field]) : undefined,
    }));
  return (
    <ConflictDialog
      conflict={error}
      differences={differences}
      onLoad={onLoad}
      onKeep={onKeep}
      onClose={onClose}
    />
  );
}
