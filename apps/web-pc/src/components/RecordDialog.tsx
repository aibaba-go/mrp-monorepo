import type { ApiError } from "@mrp/api-client";
import {
  conflictIn,
  ConflictDialog,
  FormDialog,
  useSubmissionKey,
  type Difference,
} from "@mrp/ui";
import { useState, type ReactNode } from "react";

interface Versioned {
  id: string;
  version: number;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** The dialog that creates or changes a record of a short list. Render it only while it is open:
 * each opening is a submission of its own (FR-PLAT-21). */
export function RecordDialog<R extends Versioned, V extends object>(props: {
  title: string;
  action: string;
  /** Undefined: a new one. */
  record?: R;
  /** Of a new one. */
  initialValues?: Partial<V>;
  valuesOf: (record: R) => V;
  /** What was typed, as it is sent. */
  clean: (values: V) => V;
  create: (values: V, submissionKey: string) => Promise<unknown>;
  change: (record: R, changes: Partial<V>) => Promise<unknown>;
  /** The records as they are now. */
  read: () => Promise<R[]>;
  /** Name and value of each field, for when somebody else has saved the record meanwhile. */
  fields: { [K in keyof V]?: { label: string; show: (value: V[K]) => ReactNode } };
  /** The field for the name that the server gives it, where they differ. */
  fieldOf?: (name: string) => string;
  onClose: () => void;
  children: ReactNode;
}) {
  const { title, action, valuesOf, clean, create, change, read, fields, onClose } = props;
  const submissionKey = useSubmissionKey();
  const [base, setBase] = useState(props.record);
  const [conflict, setConflict] = useState<{ error: ApiError; theirs: R; mine: Partial<V> }>();

  const orConflict = async (mine: Partial<V>, record: R) => {
    try {
      await change(record, mine);
      onClose();
    } catch (error) {
      const found = conflictIn(error);
      const theirs = found && (await read()).find(({ id }) => id === record.id);
      if (!found || !theirs) throw error;
      setConflict({ error: found, theirs, mine });
    }
  };
  const submit = async (typed: V) => {
    const values = clean(typed);
    if (!base) {
      await create(values, submissionKey(values));
      return onClose();
    }
    const before = clean(valuesOf(base)) as Record<string, unknown>;
    const mine = Object.entries(values).filter(([name, value]) => !same(value, before[name]));
    await orConflict(Object.fromEntries(mine) as Partial<V>, base);
  };

  const differences = (theirs: R, mine: Partial<V>): Difference[] => {
    const [before, now] = [valuesOf(base!), valuesOf(theirs)];
    return (Object.keys(fields) as (keyof V)[])
      .filter((name) => name in mine || !same(before[name], now[name]))
      .map((name) => ({
        field: fields[name]!.label,
        theirs: fields[name]!.show(now[name]),
        mine: name in mine ? fields[name]!.show(mine[name]!) : undefined,
      }));
  };
  return (
    <>
      <FormDialog<V>
        key={base?.version} // another version begins with its own values
        title={title}
        action={action}
        initialValues={base ? valuesOf(base) : props.initialValues}
        submit={submit}
        rename={props.fieldOf}
        onClose={onClose}
      >
        {props.children}
      </FormDialog>
      {conflict && (
        <ConflictDialog
          conflict={conflict.error}
          differences={differences(conflict.theirs, conflict.mine)}
          onLoad={() => {
            setBase(conflict.theirs);
            setConflict(undefined);
          }}
          onKeep={() => orConflict(conflict.mine, conflict.theirs)}
          onClose={() => setConflict(undefined)}
        />
      )}
    </>
  );
}
