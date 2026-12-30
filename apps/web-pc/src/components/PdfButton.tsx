import { call } from "@mrp/api-client";
import { ErrorAlert, useSubmit } from "@mrp/ui";
import { Button, Dropdown, Space } from "antd";

import { useT } from "../i18n";
import { save } from "./saveFile";

const LANGUAGES = ["th", "en"] as const;
export type Language = (typeof LANGUAGES)[number];

/** Saves a paper for a customer or a vendor (FR-DOC). A link would not say which company it is
 * about. */
export function PdfButton(props: {
  /** Asks for the file, with `parseAs: "blob"`. */
  request: (
    language?: Language,
  ) => Promise<{ data?: unknown; error?: unknown; response: Response }>;
  /** What was typed and not saved would not be in it. */
  unsaved?: boolean;
  /** Lets people choose another language than the usual one, which the server knows. */
  languages?: boolean;
}) {
  const { request, unsaved, languages } = props;
  const t = useT();
  const { run, pending, error } = useSubmit(async (language?: Language) => {
    let name = "";
    const file = await call(
      request(language).then((answer) => {
        const said = answer.response.headers.get("Content-Disposition") ?? "";
        name = /filename="([^"]+)"/.exec(said)?.[1] ?? "document.pdf";
        return answer;
      }),
    );
    save(file as Blob, name);
  });
  const shared = { disabled: unsaved, title: unsaved ? t("quotation.saveFirst") : undefined };
  const usual = (
    <Button loading={pending} {...shared} onClick={() => void run()}>
      {t("quotation.pdf")}
    </Button>
  );
  return (
    <>
      {languages ? (
        <Space.Compact>
          {usual}
          <Dropdown
            disabled={unsaved || pending}
            trigger={["click"]}
            menu={{
              items: LANGUAGES.map((key) => ({ key, label: t(`customer.language.${key}`) })),
              onClick: ({ key }) => void run(key as Language),
            }}
          >
            <Button {...shared} aria-label={t("pdf.languages")}>
              ▾
            </Button>
          </Dropdown>
        </Space.Compact>
      ) : (
        usual
      )}
      <ErrorAlert error={error} />
    </>
  );
}
