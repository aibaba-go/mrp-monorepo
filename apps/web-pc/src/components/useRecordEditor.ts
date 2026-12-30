import { ApiError } from "@mrp/api-client";
import {
  conflictIn,
  useDialog,
  useFormSubmit,
  useSubmissionKey,
  useSubmit,
  useUnsaved,
} from "@mrp/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Form } from "antd";
import { useRef, useState } from "react";
import { useNavigate } from "react-router";

import { useCompany } from "../layout/company";

export interface EditedRecord {
  id: string;
  version: number;
  deleted: boolean;
}

export type Dialog<R> =
  | { kind: "delete" | "activate" }
  | {
      kind: "conflict";
      error: ApiError;
      theirs: R;
      mine: Record<string, unknown>;
    };

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** The form of a page for one record, or for a new one: saving only what was changed, conflicts,
 * deleting and restoring. `RecordPage` shows it.
 *
 * `V` is what the fields hold; `clean` makes of it what the server takes, field by field. */
export function useRecordEditor<R extends EditedRecord, V extends object>(options: {
  record?: R;
  /** Of a new record. */
  initial: () => V;
  valuesOf: (record: R) => V;
  clean: (values: Partial<V>) => Record<string, unknown>;
  /** Not to be changed at present, whoever asks. */
  locked?: (record: R) => boolean;
  /** The beginning of its query keys and of the addresses of its pages. */
  list:
    | "items"
    | "customers"
    | "inquiries"
    | "quotations"
    | "customer-orders"
    | "purchase-orders"
    | "manufacturing-orders"
    | "shipments"
    | "feedback"
    | "vendors"
    | "boms"
    | "routings";
  /** The beginnings of other query keys whose answers depend on the record. */
  dependents?: string[];
  /** Said after a save. */
  saved: string;
  requests: {
    read: (id: string) => Promise<R>;
    create: (values: V, submissionKey: (body: unknown) => string) => Promise<R>;
    change: (record: EditedRecord, changes: Record<string, unknown>) => Promise<R>;
    remove: (record: EditedRecord) => Promise<unknown>;
    restore: (record: EditedRecord) => Promise<R>;
  };
}) {
  const { valuesOf, clean, list, requests } = options;
  /** What its permissions are called. */
  const resource = list.replaceAll("-", "_");
  const { can, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message } = App.useApp();
  const submissionKey = useSubmissionKey();
  const { dialog, open, close } = useDialog<Dialog<R>>();

  // What the changes are based on; reading the record again must not change what is being typed.
  const [base, setBase] = useState(options.record);
  const [initial] = useState<V>(() => (base ? valuesOf(base) : options.initial()));
  const [form] = Form.useForm<V>();
  const [changed, setChanged] = useState(false);
  const unsaved = useUnsaved(changed);

  /** All fields, also those that are not shown at the moment: they come back as they were. */
  const typed = () => form.getFieldsValue(true) as V;
  /** The names of the fields that differ. */
  const differing = (values: Partial<V>, then: V) => {
    const [now, before] = [clean(values), clean(then)];
    return Object.keys(now).filter((name) => name in values && !same(now[name], before[name]));
  };
  const editedSince = (then: V) => {
    const values = typed();
    const names = differing(values, then) as (keyof V)[];
    return Object.fromEntries(names.map((name) => [name, values[name]])) as Partial<V>;
  };
  /** What was typed into a record that somebody has deleted: it may be restored. */
  const kept = useRef<Partial<V>>({});

  /** After somebody has saved: the form shows it, except for what `mine` has. */
  const show = (saved: R, mine: Partial<V> = {}) => {
    setBase(() => saved);
    form.setFieldsValue({ ...valuesOf(saved), ...mine } as Parameters<
      typeof form.setFieldsValue
    >[0]);
    setChanged(Object.keys(mine).length > 0);
    queryClient.setQueryData(key(list, "one", saved.id), saved);
    for (const name of options.dependents ?? [])
      void queryClient.invalidateQueries({ queryKey: key(name) });
    void queryClient.invalidateQueries({ queryKey: key(list, "list") });
  };
  /** Something else on the page has changed the record. What is being typed stays, except for the
   * fields that were `decided` there. If a field has changed that is being typed here, and it is not
   * in `mineAnyway`, the form keeps its version: the next save then shows both values. */
  const refreshed = (saved: R, decided: (keyof V)[] = [], mineAnyway: (keyof V)[] = []) => {
    const mine = editedSince(valuesOf(base!));
    for (const name of decided) delete mine[name];
    const [before, now] = [clean(valuesOf(base!)), clean(valuesOf(saved))];
    const both = (Object.keys(mine) as (keyof V & string)[]).filter(
      (name) => !same(before[name], now[name]) && !mineAnyway.includes(name),
    );
    if (both.length === 0) show(saved, mine);
  };
  /** Runs a change of an existing record; after a conflict it shows what the others saved. */
  const orConflict = async (mine: Record<string, unknown>, change: () => Promise<unknown>) => {
    const { id } = base!;
    try {
      await change();
    } catch (error) {
      const conflict = conflictIn(error);
      if (conflict)
        open({
          kind: "conflict",
          error: conflict,
          theirs: await requests.read(id),
          mine,
        });
      else {
        if (error instanceof ApiError && error.code === "record_deleted") {
          kept.current = editedSince(valuesOf(base!));
          const deleted = await requests.read(id);
          setBase(() => deleted);
        }
        throw error;
      }
    }
  };
  const patch = async (record: EditedRecord, changes: Record<string, unknown>) => {
    const sent = { ...typed() };
    // somebody may type on while it is being saved
    show(await requests.change(record, changes), editedSince(sent));
  };

  const save = useFormSubmit(form, async (values: V) => {
    const said = () => void message.success(options.saved);
    if (base) {
      const cleaned = clean(values);
      const names = differing(values, valuesOf(base));
      const mine = Object.fromEntries(names.map((name) => [name, cleaned[name]]));
      return orConflict(mine, async () => {
        await patch(base, mine);
        said();
      });
    }
    const created = await requests.create(values, submissionKey);
    void queryClient.invalidateQueries({ queryKey: key(list, "list") });
    unsaved.saved();
    said();
    void navigate(path(`/${list}/${created.id}`), { replace: true });
  });
  const remove = () =>
    orConflict({}, async () => {
      await requests.remove(base!);
      unsaved.saved();
      await queryClient.invalidateQueries({ queryKey: key(list, "list") });
      void navigate(path(`/${list}`));
    });
  const restore = useSubmit(() =>
    orConflict({}, async () => {
      show(await requests.restore(base!), kept.current);
      kept.current = {};
    }),
  );

  return {
    ...{
      base,
      initial,
      form,
      changed,
      save,
      remove,
      restore,
      patch,
      orConflict,
      show,
    },
    ...{ dialog, open, close, resource, valuesOf },
    refreshed,
    unsavedDialog: unsaved.dialog,
    editable: base ? !base.deleted && !options.locked?.(base) && can(`${resource}:update`) : true,
    noticeChange: () => setChanged(!base || Object.keys(editedSince(valuesOf(base))).length > 0),
  };
}

export type RecordEditor<R extends EditedRecord, V extends object> = ReturnType<
  typeof useRecordEditor<R, V>
>;
