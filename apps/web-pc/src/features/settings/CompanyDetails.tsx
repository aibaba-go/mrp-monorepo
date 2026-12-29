import type { components } from "@mrp/api-client";
import { EmailField, useSend } from "@mrp/ui";
import { Button, Descriptions, Form, Input, Space, Typography } from "antd";
import { useId, useState } from "react";

import { filled, textOrNull } from "../../components/partyValues";
import { RecordDialog } from "../../components/RecordDialog";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./settings.css";

export type Settings = components["schemas"]["CompanySettings"] & { id: string };

const TEXTS = {
  name_th: "companySettings.nameTh",
  name_en: "companySettings.nameEn",
  address_th: "companySettings.addressTh",
  address_en: "companySettings.addressEn",
  tax_id: "vendor.taxId",
  branch_code: "vendor.branch",
  phone: "vendor.phone",
  email: "email",
  website: "vendor.website",
} satisfies Record<string, TextKey>;
type Name = keyof typeof TEXTS;
const NAMES = Object.keys(TEXTS) as Name[];
/** Empty fields are "", also a logo that is not there. */
type Values = Record<Name | "logo", string>;

const valuesOf = (settings: Settings): Values =>
  filled([...NAMES, "logo"] as const, (name) => settings[name]);
const clean = (values: Values): Values =>
  filled([...NAMES, "logo"] as const, (name) => values[name]?.trim());

/** What documents say about the company, to read (FR-SET-01). */
export function CompanyDetails({ settings }: { settings: Settings }) {
  const t = useT();
  return (
    <Descriptions
      column={1}
      items={[
        ...NAMES.map((name) => ({
          key: name,
          label: t(TEXTS[name]),
          children: <span className="company-lines">{settings[name] ?? "–"}</span>,
        })),
        {
          key: "logo",
          label: t("companySettings.logo"),
          children: <Logo address={settings.logo} />,
        },
      ]}
    />
  );
}

function Logo({ address }: { address?: string | null }) {
  const t = useT();
  if (!address) return "–";
  return <img className="company-logo" src={address} alt={t("companySettings.logo")} />;
}

export function CompanyDetailsDialog(props: {
  settings: Settings;
  read: () => Promise<Settings>;
  onClose: () => void;
}) {
  const t = useT();
  const { api, key } = useCompany();
  const send = useSend(key("company-settings"));
  const line = (name: Name, longest: number, extra?: string) => (
    <Form.Item name={name} label={t(TEXTS[name])} extra={extra}>
      <Input autoComplete="off" maxLength={longest} />
    </Form.Item>
  );
  const address = (name: "address_th" | "address_en") => (
    <Form.Item name={name} label={t(TEXTS[name])}>
      <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} maxLength={500} />
    </Form.Item>
  );
  const show = (value: string) => <span className="company-lines">{value || "–"}</span>;
  return (
    <RecordDialog<Settings, Values>
      title={t("companySettings.details")}
      action={t("companySettings.save")}
      record={props.settings}
      valuesOf={valuesOf}
      clean={clean}
      create={() => Promise.reject(new Error("they are always there"))}
      change={({ version }, changes) => {
        const params = { header: { "if-match": `"${version}"` } };
        const body = Object.fromEntries(
          Object.entries(changes).map(([name, value]) => [name, textOrNull(value)]),
        );
        return send(api.PATCH("/api/v1/company-settings", { params, body }));
      }}
      read={async () => [await props.read()]}
      fields={{
        ...(Object.fromEntries(
          NAMES.map((name) => [name, { label: t(TEXTS[name]), show }]),
        ) as Record<Name, { label: string; show: typeof show }>),
        logo: {
          label: t("companySettings.logo"),
          show: (value) => <Logo address={value} />,
        },
      }}
      onClose={props.onClose}
    >
      {line("name_th", 200)}
      {line("name_en", 200)}
      {address("address_th")}
      {address("address_en")}
      {line("tax_id", 50, t("vendor.taxId.hint"))}
      {line("branch_code", 5, t("vendor.branch.hint"))}
      {line("phone", 50)}
      <EmailField name="email" label={t("email")} optional />
      {line("website", 300)}
      <Form.Item name="logo" label={t("companySettings.logo")}>
        <LogoInput />
      </Form.Item>
    </RecordDialog>
  );
}

const LARGEST = 2 * 1024 * 1024;

/** `value` and `onChange` come from the form: the picture as a `data:` address, or "". */
function LogoInput(props: { value?: string; onChange?: (address: string) => void }) {
  const { value, onChange } = props;
  const t = useT();
  const id = useId();
  const [refused, setRefused] = useState(false);
  const read = (file?: File) => {
    if (!file) return;
    const fine = ["image/png", "image/jpeg"].includes(file.type) && file.size <= LARGEST;
    setRefused(!fine);
    if (!fine) return;
    const reader = new FileReader();
    reader.onload = () => onChange?.(reader.result as string);
    reader.readAsDataURL(file);
  };
  return (
    <Space direction="vertical">
      {value && <Logo address={value} />}
      <Space>
        <input
          id={id}
          type="file"
          accept="image/png,image/jpeg"
          aria-label={t("companySettings.logo.choose")}
          onChange={(event) => {
            read(event.target.files?.[0]);
            event.target.value = ""; // so that the same file can be chosen again
          }}
        />
        {value && (
          <Button size="small" onClick={() => onChange?.("")}>
            {t("companySettings.logo.remove")}
          </Button>
        )}
      </Space>
      <Typography.Text type={refused ? "danger" : "secondary"} role={refused ? "alert" : undefined}>
        {t("companySettings.logo.hint")}
      </Typography.Text>
    </Space>
  );
}
