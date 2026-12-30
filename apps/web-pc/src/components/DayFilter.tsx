import { Input } from "antd";
import { useState } from "react";

import "./DayFilter.css";

interface Props {
  label: string;
  value?: string;
  max?: string;
  onChosen: (day?: string) => void;
}

/** A day above a list. */
export function DayFilter(props: Props) {
  return (
    <label className="day-filter">
      {props.label}
      {/* the key: an address that was opened or cleared shows in the field */}
      <Day key={props.value} {...props} />
    </label>
  );
}

/** Counts when the field is left or with Enter: while a year is typed, 0002 is a date as well. */
function Day({ value = "", max = "2999-12-31", onChosen }: Props) {
  const [typed, setTyped] = useState(value);
  const choose = () => {
    const day = typed > max ? max : typed; // the keyboard does not know the limit
    setTyped(day);
    if (day !== value) onChosen(day || undefined);
  };
  return (
    <Input
      type="date"
      min="1900-01-01"
      max={max}
      value={typed}
      onChange={(event) => setTyped(event.target.value)}
      onPressEnter={choose}
      onBlur={choose}
    />
  );
}

/** A day of an address: somebody can write anything there. */
export const dayIn = (text?: string) =>
  text && /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text)) ? text : undefined;
