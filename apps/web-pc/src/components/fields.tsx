import { useErrorText, useLanguage } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Form, Input, Select } from "antd";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { useT } from "../i18n";
import { isPercent } from "./quantities";

/** A whole number from 0, like a number of days. */
export function WholeField(props: {
  name: string;
  label: string;
  least?: number;
  most: number;
  unit?: string;
  extra?: ReactNode;
  required?: boolean;
}) {
  const { name, label, least = 0, most, unit, extra, required } = props;
  const t = useT();
  const message = t("wholeNumber", { least, most });
  return (
    <Form.Item
      name={name}
      label={label}
      extra={extra}
      validateTrigger="onSubmit"
      validateFirst
      rules={[
        ...(required ? [{ required, whitespace: true, message: t("required") }] : []),
        { pattern: /^\s*[0-9]*\s*$/, message },
        {
          validator: (_, value?: string) =>
            !value?.trim() || (Number(value) >= least && Number(value) <= most)
              ? Promise.resolve()
              : Promise.reject(new Error(message)),
        },
      ]}
    >
      <Input autoComplete="off" inputMode="numeric" suffix={unit} />
    </Form.Item>
  );
}

/** 0 to 100 with at most two decimals; empty counts as none. */
export function PercentField(props: {
  name: string | (string | number)[];
  label: string;
  extra?: ReactNode;
}) {
  const t = useT();
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      extra={props.extra}
      validateTrigger="onSubmit"
      rules={[
        {
          validator: (_, value?: string) =>
            !value?.trim() || isPercent(value)
              ? Promise.resolve()
              : Promise.reject(new Error(t("percent.wrong"))),
        },
      ]}
    >
      <Input autoComplete="off" inputMode="decimal" suffix="%" />
    </Form.Item>
  );
}

// ISO 3166
const COUNTRIES = (
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR " +
  "BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ " +
  "EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW " +
  "GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY " +
  "KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV " +
  "MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY " +
  "QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG " +
  "TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW"
).split(" ");

export function useCountryName() {
  const lang = useLanguage((s) => s.lang);
  const names = useMemo(() => new Intl.DisplayNames([lang], { type: "region" }), [lang]);
  return (code: string) => names.of(code) ?? code;
}

export function CountryField({
  name,
  label,
}: {
  name: string | (string | number)[];
  label: string;
}) {
  const nameOf = useCountryName();
  const options = COUNTRIES.map((value) => ({ value, label: nameOf(value) }));
  options.sort((a, b) => a.label.localeCompare(b.label));
  return (
    <Form.Item name={name} label={label}>
      <Select showSearch optionFilterProp="label" options={options} />
    </Form.Item>
  );
}

interface Choice {
  id: string;
  code: string;
  name: string;
}

/** Chooses a record of a list that may be long: the server searches while somebody types. */
export function RecordSelect<T extends Choice>(props: {
  /** Read out where no label stands above it. */
  label?: string;
  queryKey: string[];
  /** The first ones that `q` finds. */
  find: (q?: string) => Promise<T[]>;
  /** The one that is chosen at the beginning. */
  record?: Choice;
  onChosen?: (record: T) => void;
  allowClear?: boolean;
  disabled?: boolean;
  placeholder?: string;
  // from Form.Item
  id?: string;
  value?: string;
  onChange?: (id?: string) => void;
}) {
  const { record, value, onChange, onChosen } = props;
  const t = useT();
  const errorText = useErrorText();
  const [opened, setOpened] = useState(false);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<Choice | undefined>(record);
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  const found = useQuery({
    queryKey: [...props.queryKey, "choice", q],
    queryFn: () => props.find(q || undefined),
    enabled: opened, // a page may have many of them
  });
  // Never the answer to what was typed before: Enter would choose the first of it.
  const searching = found.isPending || typed.trim() !== q;
  const records = searching ? [] : (found.data ?? []);
  const option = ({ id, code, name }: Choice) => ({ value: id, label: `${code} ${name}` });
  const options = records.map(option);
  // Without it the field would show an ID as soon as the list has other records.
  const known = [chosen, record].find((one) => one?.id === value);
  if (known && !typed && !options.some((one) => one.value === known.id))
    options.unshift(option(known));
  return (
    <Select
      id={props.id}
      aria-label={props.label}
      placeholder={props.placeholder}
      allowClear={props.allowClear}
      {...(props.disabled && { disabled: true })}
      value={value}
      showSearch
      filterOption={false}
      onOpenChange={(open) => open && setOpened(true)}
      onSearch={setTyped}
      loading={opened && searching}
      notFoundContent={
        searching ? t("searching") : found.error ? errorText(found.error) : t("nothingFound")
      }
      onChange={(id?: string) => {
        const one = records.find((candidate) => candidate.id === id);
        if (one) {
          setChosen(one);
          onChosen?.(one);
        }
        onChange?.(id);
      }}
      options={options}
    />
  );
}

export function RecordField<T extends Choice>({
  name,
  label,
  hideLabel,
  ...select
}: {
  name: string | (string | number)[];
  label: string;
  /** Read out only, where the place of the field says what it is. */
  hideLabel?: boolean;
  queryKey: string[];
  find: (q?: string) => Promise<T[]>;
  record?: Choice;
  onChosen?: (record: T) => void;
}) {
  const t = useT();
  return (
    <Form.Item
      name={name}
      label={hideLabel ? undefined : label}
      validateTrigger="onSubmit"
      rules={[{ required: true, message: t("required") }]}
    >
      <RecordSelect<T> {...select} label={hideLabel ? label : undefined} />
    </Form.Item>
  );
}
