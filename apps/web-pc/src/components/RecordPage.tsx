import {
  ConfirmDialog,
  ConflictDialog,
  ErrorAlert,
  PageHeader,
  StatusTag,
  type Difference,
} from "@mrp/ui";
import { Alert, Button, Form, Space } from "antd";
import type { ReactNode } from "react";

import { useT } from "../i18n";
import { useCompany } from "../layout/company";
import "./RecordPage.css";
import type { EditedRecord, RecordEditor } from "./useRecordEditor";

/** The page around the fields of `useRecordEditor`: title, buttons, the form, and the dialogs. */
export function RecordPage<
  R extends EditedRecord & { code: string; name?: string | null },
  V extends object,
>(props: {
  editor: RecordEditor<R, V>;
  /** The beginning of its texts: "item.new", "item.save" … */
  texts:
    | "item"
    | "customer"
    | "inquiry"
    | "quotation"
    | "order"
    | "purchase"
    | "production"
    | "shipment"
    | "feedback"
    | "vendor"
    | "bom"
    | "routing";
  /** Where it may have no name of its own. */
  nameOf?: (record: R) => string;
  tag?: ReactNode;
  /** Where the permission alone does not say it. */
  mayDelete?: boolean;
  /** Before "Delete". */
  actions?: ReactNode;
  /** Name and value of a field, for when somebody else has saved the record meanwhile. */
  field: (name: string, value: unknown, theirs: R) => { label: string; text: ReactNode };
  /** What is compared then; the fields of the form if left out. */
  compared?: (record: R) => Record<string, unknown>;
  children: ReactNode;
}) {
  const { editor, texts, field } = props;
  const { base, dialog, close, editable } = editor;
  const t = useT();
  const { can } = useCompany();
  const mayDelete = props.mayDelete ?? can(`${editor.resource}:delete`);
  const name = base ? (props.nameOf?.(base) ?? base.name ?? "") : "";

  const differences = (theirs: R, mine: Record<string, unknown>): Difference[] => {
    const compared = props.compared ?? (editor.valuesOf as (record: R) => Record<string, unknown>);
    const [before, now] = [compared(base!), compared(theirs)];
    return Object.keys(before)
      .filter((name) => name in mine || JSON.stringify(before[name]) !== JSON.stringify(now[name]))
      .map((name) => ({
        field: field(name, now[name], theirs).label,
        theirs: field(name, now[name], theirs).text,
        mine: name in mine ? field(name, mine[name], theirs).text : undefined,
      }));
  };
  return (
    <>
      {editor.unsavedDialog}
      <PageHeader
        title={base ? `${base.code} ${name}` : t(`${texts}.new`)}
        tag={
          base && (
            <>
              {props.tag}
              {base.deleted && <StatusTag tone="neutral">{t(`${texts}.state.deleted`)}</StatusTag>}
            </>
          )
        }
        actions={
          base &&
          !base.deleted && (
            <Space wrap>
              {props.actions}
              {mayDelete && (
                <Button danger onClick={() => editor.open({ kind: "delete" })}>
                  {t(`${texts}.delete`)}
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
          message={t(`${texts}.deleted`)}
          action={
            mayDelete && (
              <Button
                size="small"
                loading={editor.restore.pending}
                onClick={() => void editor.restore.run()}
              >
                {t(`${texts}.restore`)}
              </Button>
            )
          }
          style={{ marginBottom: 16 }}
        />
      )}
      <ErrorAlert error={editor.restore.error} />
      <Form<V>
        className="record-form"
        name={texts}
        form={editor.form}
        layout="vertical"
        requiredMark={false}
        disabled={!editable}
        initialValues={editor.initial}
        onValuesChange={editor.noticeChange}
        onFinish={(values) => void editor.save.run(values)}
      >
        <ErrorAlert error={editor.save.error} />
        {props.children}
        {editable && (
          <Button type="primary" htmlType="submit" loading={editor.save.pending}>
            {t(`${texts}.save`)}
          </Button>
        )}
      </Form>
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t(`${texts}.delete.title`, { name })}
          action={t(`${texts}.delete`)}
          danger
          onConfirm={editor.remove}
          onClose={close}
        >
          {t(`${texts}.delete.text`)}
        </ConfirmDialog>
      )}
      {dialog?.kind === "conflict" && (
        <ConflictDialog
          conflict={dialog.error}
          differences={differences(dialog.theirs, dialog.mine)}
          onLoad={() => {
            editor.show(dialog.theirs);
            close();
          }}
          onKeep={() =>
            editor.orConflict(dialog.mine, async () => {
              await editor.patch(dialog.theirs, dialog.mine);
              close();
            })
          }
          onClose={close}
        />
      )}
    </>
  );
}
