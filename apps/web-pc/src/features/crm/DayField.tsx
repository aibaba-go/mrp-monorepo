import { Button, Form, Input, Space } from "antd";

import { useT } from "../../i18n";
import { dayFromToday } from "./fields";

/** A day to come, with the usual ones one press away. */
export function DayField({ name, label }: { name: string; label: string }) {
  return (
    <Form.Item name={name} label={label}>
      <DayInput label={label} />
    </Form.Item>
  );
}

/** `value`, `onChange` and `id` come from the form: a press counts like typing. */
function DayInput(props: {
  label: string;
  id?: string;
  value?: string;
  onChange?: (day: string) => void;
}) {
  const { label, id, value, onChange } = props;
  const t = useT();
  const usual = [
    ["day.tomorrow", () => dayFromToday(1)],
    ["day.week", () => dayFromToday(7)],
    ["day.month", () => dayFromToday(0, 1)],
    ["day.none", () => ""],
  ] as const;
  return (
    <>
      <Input
        id={id}
        type="date"
        aria-label={label}
        min="1900-01-01"
        max="2999-12-31"
        value={value}
        onChange={(event) => onChange?.(event.target.value)}
      />
      <Space size={4} wrap className="day-field__usual">
        {usual.map(([text, day]) => (
          <Button key={text} size="small" onClick={() => onChange?.(day())}>
            {t(text)}
          </Button>
        ))}
      </Space>
    </>
  );
}
