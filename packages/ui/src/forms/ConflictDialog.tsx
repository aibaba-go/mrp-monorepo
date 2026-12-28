import { ApiError } from "@mrp/api-client";
import { Button, Modal, Table, Typography } from "antd";
import { useRef, type ReactNode } from "react";

import { useMoment } from "../i18n/moment";
import { useUiT } from "../i18n/messages";
import { ErrorAlert } from "../errors/ErrorPanel";
import { useSubmit } from "./useSubmit";

/** The answer to a change that was based on an old version, or undefined. */
export const conflictIn = (error: unknown): ApiError | undefined =>
  error instanceof ApiError && error.code === "version_conflict" ? error : undefined;

export interface Difference {
  field: string;
  theirs: ReactNode;
  /** Undefined: I have not changed this field, so theirs stays. */
  mine?: ReactNode;
}

/** Somebody else has saved the same record meanwhile (FR-COM-11). Nothing is decided without the
 * person: closing the dialog leaves everything as it was typed. */
export function ConflictDialog(props: {
  conflict: ApiError;
  differences: Difference[];
  onLoad: () => void;
  onKeep: () => Promise<unknown>;
  onClose: () => void;
}) {
  const { conflict, differences, onLoad, onKeep, onClose } = props;
  const t = useUiT();
  const moment = useMoment();
  const keep = useSubmit(onKeep);
  const { name, actor, at } = conflict.details;
  const who = name || t(actor === "operator" ? "somebody.operator" : "somebody");
  const mine = differences.some((difference) => difference.mine !== undefined);
  return (
    <Modal
      open
      width={640}
      title={t("conflict.title")}
      onCancel={onClose}
      closable={!keep.pending} // closing would not stop the request
      keyboard={!keep.pending}
      maskClosable={false}
      footer={[
        <Button key="load" onClick={onLoad} disabled={keep.pending}>
          {t("conflict.load")}
        </Button>,
        mine && (
          <Button key="keep" type="primary" loading={keep.pending} onClick={() => void keep.run()}>
            {t("conflict.keep")}
          </Button>
        ),
      ]}
    >
      <ErrorAlert error={keep.error} />
      <Typography.Paragraph>
        {t("conflict.text", { who, when: at ? moment(String(at)) : "" })}
      </Typography.Paragraph>
      <Table<Difference>
        size="small"
        rowKey="field"
        dataSource={differences}
        pagination={false}
        columns={[
          { title: t("conflict.field"), dataIndex: "field" },
          { title: t("conflict.theirs"), dataIndex: "theirs" },
          {
            title: t("conflict.mine"),
            render: (_, row) => row.mine ?? t("conflict.unchanged"),
          },
        ]}
      />
    </Modal>
  );
}

/** The key that tells the server that two requests are the same submission (FR-PLAT-21): it stays
 * while the content stays, so pressing "Save" again after a lost answer creates nothing twice.
 * For one form; after a success the form is left. */
export function useSubmissionKey(): (content: unknown) => string {
  const last = useRef<{ content: string; key: string }>();
  return (content) => {
    const text = JSON.stringify(content);
    if (last.current?.content !== text)
      last.current = { content: text, key: crypto.randomUUID() };
    return last.current.key;
  };
}
