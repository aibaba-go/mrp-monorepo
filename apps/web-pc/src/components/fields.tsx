import { useErrorText, useLanguage } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Form, Input, Select } from "antd";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { useT } from "../i18n";

/** A whole number from 0, like a number of days. */
export function WholeField(props: {
  name: string;
  label: string;
  most: number;
  unit?: string;
  extra?: ReactNode;
  required?: boolean;
}) {
  const { name, label, most, unit, extra, required } = props;
  const t = useT();
  const message = t("wholeNumber", { most });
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
            Number(value ?? "") <= most ? Promise.resolve() : Promise.reject(new Error(message)),
        },
      ]}
    >
      <Input autoComplete="off" inputMode="numeric" suffix={unit} />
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

export function CountryField({ name, label }: { name: string; label: string }) {
  const nameOf = useCountryName();
  const options = COUNTRIES.map((value) => ({ value, label: nameOf(value) }));
  options.sort((a, b) => a.label.localeCompare(b.label));
  return (
    <Form.Item name={name} label={label}>
      <Select showSearch optionFilterProp="label" options={options} />
    </Form.Item>
  );
}

/** Chooses a record of a list that may be long: the server searches while somebody types. */
export function RecordField<T extends { id: string; code: string; name: string }>(props: {
  name: string;
  label: string;
  queryKey: string[];
  /** The first ones that `q` finds. */
  find: (q?: string) => Promise<T[]>;
  onChosen: (record: T) => void;
}) {
  const t = useT();
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<{ value: string; label: string }>();
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  const found = useQuery({
    queryKey: [...props.queryKey, "choice", q],
    queryFn: () => props.find(q || undefined),
  });
  const errorText = useErrorText();
  // Never the answer to what was typed before: Enter would choose the first of it.
  const searching = found.isPending || typed.trim() !== q;
  const records = searching ? [] : (found.data ?? []);
  const options = records.map(({ id, code, name }) => ({
    value: id,
    label: `${code} ${name}`,
  }));
  // Without it the field would show an ID as soon as the list has other records.
  if (chosen && !typed && !options.some(({ value }) => value === chosen.value))
    options.unshift(chosen);
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      validateTrigger="onSubmit"
      rules={[{ required: true, message: t("required") }]}
    >
      <Select
        showSearch
        filterOption={false}
        onSearch={setTyped}
        loading={searching}
        notFoundContent={
          searching ? t("searching") : found.error ? errorText(found.error) : t("nothingFound")
        }
        onSelect={(value: string, option) => {
          setChosen(option);
          const record = records.find(({ id }) => id === value);
          if (record) props.onChosen(record);
        }}
        options={options}
      />
    </Form.Item>
  );
}
