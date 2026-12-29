import { call, type components } from "@mrp/api-client";
import { DecimalField, useDecimal } from "@mrp/ui";
import { Alert, Button, Form, Input, Select } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router";

import { RecordPage } from "../../components/RecordPage";
import { useRecordEditor, type EditedRecord } from "../../components/useRecordEditor";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  cleanRouting,
  EMPTY_HEAD,
  HEAD_FIELDS,
  nameOf,
  NEW_OPERATION,
  operationsOf,
  RECIPE_FIELDS,
  routingValues,
  type Center,
  type Item,
  type Routing,
  type RoutingValues,
} from "./fields";
import { HeadFields, NotesField } from "./HeadFields";
import { RowTools } from "./RowTools";
import { Versions } from "./Versions";
import "./recipes.css";

type Schemas = components["schemas"];

const params = ({ id, version }: EditedRecord) => ({
  path: { routing_id: id },
  header: { "if-match": `"${version}"` },
});

/** PG-MFD-05: a routing, or a new one, which may begin as a copy of `original` or for an item. */
export function RoutingEditor(props: {
  routing?: Routing;
  original?: Routing;
  item?: Item;
  centers: Center[];
}) {
  const { original, item, centers } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const [product, setProduct] = useState<{ id: string; code: string; name: string } | undefined>(
    item,
  );
  const mayCosts = can("costs:update");
  const clean = cleanRouting((id) => centers.find((center) => center.id === id)?.kind === "wait");
  const editor = useRecordEditor<Routing, RoutingValues>({
    record: props.routing,
    initial: () => ({
      ...EMPTY_HEAD,
      item_id: item?.id,
      operations: original
        ? operationsOf(original.operations).map((operation) => ({
            ...operation,
            id: undefined,
            ...(!mayCosts && { fixed_cost: undefined, variable_cost: undefined }),
          }))
        : [NEW_OPERATION],
    }),
    valuesOf: routingValues,
    clean,
    list: "routings",
    saved: t("routing.saved"),
    requests: {
      read: (id) =>
        call(api.GET("/api/v1/routings/{routing_id}", { params: { path: { routing_id: id } } })),
      create: (values, submissionKey) => {
        const cleaned = { ...clean(values), item_id: values.item_id };
        const filled = Object.entries(cleaned).filter(([, value]) => value != null);
        const body = Object.fromEntries(filled) as unknown as Schemas["NewRouting"];
        const header = { "idempotency-key": submissionKey(body) };
        return call(api.POST("/api/v1/routings", { params: { header }, body }));
      },
      change: (routing, body) =>
        call(api.PATCH("/api/v1/routings/{routing_id}", { params: params(routing), body })),
      remove: (routing) =>
        call(api.DELETE("/api/v1/routings/{routing_id}", { params: params(routing) })),
      restore: (routing) =>
        call(api.POST("/api/v1/routings/{routing_id}/restore", { params: params(routing) })),
    },
  });
  const { base, changed, editable } = editor;
  const nameOfCenter = (id?: string) => centers.find((center) => center.id === id)?.name;
  return (
    <>
      <RecordPage
        editor={editor}
        texts="routing"
        nameOf={nameOf}
        actions={
          can("routings:create") && (
            <Button onClick={() => void navigate(path(`/routings/new?copy=${base!.id}`))}>
              {t("item.copy")}
            </Button>
          )
        }
        field={(name, value) => ({
          label: t({ ...HEAD_FIELDS, ...RECIPE_FIELDS }[name as keyof typeof HEAD_FIELDS]),
          text:
            name === "operations" ? (
              <OperationTable
                operations={(value as Routing["operations"]).map((operation) => ({
                  ...operation,
                  work_center_name: nameOfCenter(operation.work_center_id) ?? "–",
                }))}
              />
            ) : (
              (value as string) || "–"
            ),
        })}
      >
        {original && !base && !mayCosts && (
          <Alert type="info" showIcon message={t("routing.copy.noCosts")} className="recipe-note" />
        )}
        <HeadFields base={base} product={product} onProduct={setProduct} />
        <OperationFields centers={centers} editable={editable} />
        <NotesField />
      </RecordPage>
      {base && (
        <Versions<Schemas["RoutingVersion"]>
          revision={base.revision}
          queryKey={key("routings", "versions", base.id)}
          list={() => {
            const address = { routing_id: base.id };
            return call(
              api.GET("/api/v1/routings/{routing_id}/versions", { params: { path: address } }),
            );
          }}
          read={(number) => {
            const address = { routing_id: base.id, number };
            return call(
              api.GET("/api/v1/routings/{routing_id}/versions/{number}", {
                params: { path: address },
              }),
            );
          }}
          show={(version) => <OperationTable operations={version.operations} />}
          restore={
            editable &&
            // its costs could be another person's, and would be lost without the right to see them
            can("costs:update") &&
            ((version) => {
              const mine = clean({ operations: operationsOf(version.operations) });
              return editor.orConflict(mine, () => editor.patch(base, mine));
            })
          }
          unsaved={changed}
        />
      )}
    </>
  );
}

/** The operations to read: of a version, or of somebody else after a conflict. */
function OperationTable(props: {
  operations: (Pick<
    Schemas["PastOperation"],
    "work_center_name" | "description" | "cycle_minutes" | "fixed_cost" | "variable_cost"
  > & { setup_minutes?: string; capacity?: string })[];
}) {
  const t = useT();
  const decimal = useDecimal();
  return (
    <ol className="recipe-lines">
      {props.operations.map((operation, index) => {
        const { setup_minutes: setup = "0", cycle_minutes: cycle, capacity = "1" } = operation;
        const { fixed_cost: fixed, variable_cost: variable } = operation;
        const details = [
          setup !== "0" && `${t("operation.setup")} ${decimal(setup)}`,
          `${t("operation.cycle")} ${decimal(cycle)}`,
          capacity !== "1" && `${t("operation.capacity")} ${decimal(capacity)}`,
          fixed && fixed !== "0" && `${t("operation.fixed")} ${decimal(fixed, 2)}`,
          variable && variable !== "0" && `${t("operation.variable")} ${decimal(variable, 2)}`,
        ];
        return (
          <li key={index}>
            {operation.work_center_name}: {operation.description} (
            {details.filter(Boolean).join(", ")})
          </li>
        );
      })}
    </ol>
  );
}

function OperationFields({ centers, editable }: { centers: Center[]; editable: boolean }) {
  const t = useT();
  return (
    <Form.Item label={t("routing.operations")}>
      <Form.List
        name="operations"
        rules={[
          {
            validator: (_, operations?: unknown[]) =>
              operations?.length
                ? Promise.resolve()
                : Promise.reject(new Error(t("routing.noOperations"))),
          },
        ]}
      >
        {(fields, { add, remove, move }, { errors }) => (
          <>
            {fields.map(({ key, name: index }) => (
              <fieldset key={key} className="operation">
                <legend>{t("operation", { n: index + 1 })}</legend>
                <OneOperation index={index} centers={centers} />
                {editable && (
                  <RowTools index={index} count={fields.length} move={move} remove={remove} />
                )}
              </fieldset>
            ))}
            <Form.ErrorList errors={errors} />
            {editable && fields.length < 100 && (
              <Button type="dashed" onClick={() => add(NEW_OPERATION)}>
                {t("routing.addOperation")}
              </Button>
            )}
          </>
        )}
      </Form.List>
    </Form.Item>
  );
}

function OneOperation({ index, centers }: { index: number; centers: Center[] }) {
  const t = useT();
  const { can } = useCompany();
  const form = Form.useFormInstance<RoutingValues>();
  const centerId = Form.useWatch(["operations", index, "work_center_id"], form) as
    | string
    | undefined;
  const waits = centers.find(({ id }) => id === centerId)?.kind === "wait";
  const [see, change] = [can("costs:read"), can("costs:update")];
  const number = (name: string, label: string, options: object = {}) => (
    <DecimalField name={[index, name]} label={label} {...options} />
  );
  return (
    <div className="operation__fields">
      {/* tells the server which operation it is, for costs that somebody may not see */}
      <Form.Item name={[index, "id"]} hidden>
        <Input />
      </Form.Item>
      <Form.Item
        name={[index, "work_center_id"]}
        label={t("center")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Select
          showSearch
          optionFilterProp="label"
          options={centers.map(({ id, name }) => ({ value: id, label: name }))}
        />
      </Form.Item>
      <Form.Item
        className="operation__description"
        name={[index, "description"]}
        label={t("operation.description")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={500} />
      </Form.Item>
      {!waits && number("setup_minutes", t("operation.setup"), { unit: t("minutes") })}
      {number("cycle_minutes", t(waits ? "operation.wait" : "operation.cycle"), {
        unit: t("minutes"),
      })}
      {!waits && (
        <>
          {number("capacity", t("operation.capacity"), { required: "positive" })}
          {(see || change) && (
            <>
              {number("fixed_cost", t("operation.fixed"), { unit: "THB", disabled: !change })}
              {number("variable_cost", t("operation.variable"), {
                unit: "THB",
                disabled: !change,
              })}
            </>
          )}
        </>
      )}
    </div>
  );
}
