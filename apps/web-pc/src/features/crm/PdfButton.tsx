import { call } from "@mrp/api-client";
import { ErrorAlert, useSubmit } from "@mrp/ui";
import { Button } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";

/** Saves the paper for the customer (FR-DOC-01). A link would not say which company it is about. */
export function PdfButton(props: {
  quotation: { id: string };
  number: number;
  /** What was typed and not saved would not be in it. */
  unsaved?: boolean;
}) {
  const { quotation, number, unsaved } = props;
  const t = useT();
  const { api } = useCompany();
  const { run, pending, error } = useSubmit(async () => {
    const params = { path: { quotation_id: quotation.id, number } };
    const path = "/api/v1/quotations/{quotation_id}/versions/{number}/document";
    let name = "";
    const request = api.GET(path, { params, parseAs: "blob" }).then((answer) => {
      const said = answer.response.headers.get("Content-Disposition") ?? "";
      name = /filename="([^"]+)"/.exec(said)?.[1] ?? "quotation.pdf";
      return answer;
    });
    const file = (await call(request)) as Blob;
    const address = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = address;
    link.download = name;
    link.click();
    // not at once: some browsers read it only after a moment
    setTimeout(() => URL.revokeObjectURL(address), 60_000);
  });
  return (
    <>
      <Button
        loading={pending}
        disabled={unsaved}
        title={unsaved ? t("quotation.saveFirst") : undefined}
        onClick={() => void run()}
      >
        {t("quotation.pdf")}
      </Button>
      <ErrorAlert error={error} />
    </>
  );
}
