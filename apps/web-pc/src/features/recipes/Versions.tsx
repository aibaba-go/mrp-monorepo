import type { components } from "@mrp/api-client";
import { ErrorAlert, QueryView, useDialog, useMoment, useSubmit } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Modal, Table, Typography } from "antd";
import type { ReactNode } from "react";

import { useT } from "../../i18n";

type Version = components["schemas"]["VersionSummary"];

/** Every version of a BOM or routing, to look at and to use again (FR-MFD-16). */
export function Versions<V extends Version>(props: {
  /** The present one. */
  revision: number;
  queryKey: string[];
  list: () => Promise<Version[]>;
  read: (number: number) => Promise<V>;
  show: (version: V) => ReactNode;
  /** Makes the content of an old one the present one. */
  restore: false | ((version: V) => Promise<unknown>);
  /** Something was typed and not saved: it would be mixed up with the old version. */
  unsaved: boolean;
}) {
  const { revision, queryKey } = props;
  const t = useT();
  const moment = useMoment();
  const { dialog, open, close } = useDialog<number>();
  const versions = useQuery({
    queryKey: [...queryKey, String(revision)],
    queryFn: props.list,
  });
  return (
    <section className="recipe-section" aria-label={t("versions")}>
      <Typography.Title level={2}>{t("versions")}</Typography.Title>
      <QueryView query={versions}>
        {(rows) => (
          <Table<Version>
            rowKey="number"
            size="small"
            dataSource={rows}
            pagination={rows.length > 10 && { pageSize: 10, showSizeChanger: false }}
            columns={[
              {
                title: t("recipe.version"),
                render: (_, { number }) =>
                  number === revision ? t("versions.present", { number }) : number,
              },
              { title: t("log.time"), render: (_, { at }) => moment(at) },
              {
                title: t("log.person"),
                render: (_, { actor_kind, actor_name }) =>
                  actor_name ?? t(actor_kind === "operator" ? "log.operator" : "log.system"),
              },
              {
                title: t("actions"),
                render: (_, { number }) => (
                  <Button
                    size="small"
                    aria-label={`${t("versions.show")}: ${number}`}
                    onClick={() => open(number)}
                  >
                    {t("versions.show")}
                  </Button>
                ),
              },
            ]}
          />
        )}
      </QueryView>
      {dialog !== undefined && <OneVersion {...props} number={dialog} onClose={close} />}
    </section>
  );
}

function OneVersion<V extends Version>(props: {
  number: number;
  revision: number;
  queryKey: string[];
  read: (number: number) => Promise<V>;
  show: (version: V) => ReactNode;
  restore: false | ((version: V) => Promise<unknown>);
  unsaved: boolean;
  onClose: () => void;
}) {
  const { number, revision, restore, unsaved, onClose } = props;
  const t = useT();
  const version = useQuery({
    queryKey: [...props.queryKey, "one", String(number)],
    queryFn: () => props.read(number),
  });
  const use = useSubmit(async () => {
    if (!restore || !version.data) return;
    await restore(version.data);
    onClose();
  });
  return (
    <Modal
      open
      title={t("versions.one", { number })}
      onCancel={onClose}
      footer={
        restore && number !== revision ? (
          <Button
            type="primary"
            loading={use.pending}
            disabled={unsaved || !version.data}
            title={unsaved ? t("item.saveFirst") : undefined}
            onClick={() => void use.run()}
          >
            {t("versions.restore")}
          </Button>
        ) : null
      }
    >
      <ErrorAlert error={use.error} />
      <QueryView query={version}>{props.show}</QueryView>
    </Modal>
  );
}
