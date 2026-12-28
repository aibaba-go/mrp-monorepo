import { ApiError, type MessageKey } from "@mrp/api-client";
import type { FormInstance } from "antd";
import { useCallback, useRef, useState } from "react";

import { useErrorText } from "../errors/messages";

/** One request at a time for a button or form (AC-COM-28): calls while one is running are
 * ignored. `error` is what the last run threw, until the next one. */
export function useSubmit<A extends unknown[]>(action: (...args: A) => Promise<unknown>) {
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>();
  const run = async (...args: A): Promise<void> => {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError(undefined);
    try {
      await action(...args);
    } catch (thrown) {
      setError(thrown);
    } finally {
      busy.current = false;
      setPending(false);
    }
  };
  const reset = useCallback(() => setError(undefined), []);
  return { run, pending, error, reset };
}

/** The field that a reason of the backend is about. */
export type FieldOf<V> = Partial<Record<MessageKey, keyof V & string>>;

/** `useSubmit` for a form: a refusal that concerns a field stands at that field and what was
 * typed stays; `error` is only what concerns no field (FR-COM-06).
 *
 * `fieldOf` names the field for reasons that the backend gives without one. */
export function useFormSubmit<V extends object>(
  form: FormInstance<V>,
  action: (values: V) => Promise<unknown>,
  fieldOf: FieldOf<V> = {},
) {
  const text = useErrorText();
  return useSubmit(async (values: V) => {
    try {
      await action(values);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      const own = fieldOf[error.messageKey];
      const known = [...error.fields, ...(own ? [own] : [])].filter((name) => name in values);
      if (known.length === 0) throw error;
      const errors = [text(error)];
      form.setFields(known.map((name) => ({ name, errors })) as Parameters<typeof form.setFields>[0]);
      form.getFieldInstance(known[0] as never)?.focus?.();
    }
  });
}
