import { Button, Input } from "antd";
import { useState, type ReactNode } from "react";

import { useUiT } from "../i18n/messages";
import type { ListState } from "./useListState";
import "./ListFilters.css";

/** The filters above a list, and the button that takes all of them away. */
export function ListFilters(props: { state: ListState; children: ReactNode }) {
  const t = useUiT();
  return (
    <div className="list-filters" role="search">
      {props.children}
      {props.state.filtered && <Button onClick={props.state.clear}>{t("list.clear")}</Button>}
    </div>
  );
}

/** Searches with Enter or when the field is left, not with every letter. */
export function SearchField(props: {
  label: string;
  value?: string;
  onSearch: (q?: string) => void;
}) {
  // the key: an address that was opened or cleared shows in the field
  return <Field key={props.value} {...props} />;
}

function Field({ label, value = "", onSearch }: Parameters<typeof SearchField>[0]) {
  const t = useUiT();
  const [typed, setTyped] = useState(value);
  const search = () => typed.trim() !== value && onSearch(typed.trim() || undefined);
  return (
    <Input
      type="search"
      aria-label={label}
      placeholder={label}
      title={t("list.searchHint")}
      maxLength={200}
      value={typed}
      onChange={(event) => setTyped(event.target.value)}
      onPressEnter={search}
      onBlur={search}
    />
  );
}
