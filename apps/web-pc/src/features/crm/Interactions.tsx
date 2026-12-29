import { call } from "@mrp/api-client";
import {
  ConfirmDialog,
  DataList,
  SearchField,
  useDialog,
  useListState,
  useMoment,
  useSend,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Typography } from "antd";

import { RowActions } from "../../components/RowActions";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { KINDS, type Customer, type Interaction } from "./fields";
import { InteractionDialog, type Decided } from "./InteractionDialog";

type Dialog = { kind: "new" } | { kind: "edit" | "delete"; interaction: Interaction };
const FILTERS = ["q"] as const;

/** What was talked about, on the page of a customer (FR-CRM-04). `onChanged` gets the customer as
 * it is afterwards, and what was decided about it. */
export function Interactions(props: {
  customer: Customer;
  onChanged: (customer: Customer, decided: Decided) => void;
}) {
  const { customer, onChanged } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const moment = useMoment();
  const state = useListState(FILTERS);
  const send = useSend(key("interactions"));
  const { dialog, open, close } = useDialog<Dialog>();
  const query = { page: state.page, q: state.filters.q };
  const interactions = useQuery({
    queryKey: key("interactions", customer.id, JSON.stringify(query)),
    queryFn: () =>
      call(
        api.GET("/api/v1/customers/{customer_id}/interactions", {
          params: { path: { customer_id: customer.id }, query },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const mayEdit = can("customers:update") && !customer.deleted;
  const { data } = interactions;
  return (
    <section className="interactions" aria-label={t("interactions")}>
      <div className="interactions__header">
        <Typography.Title level={2}>{t("interactions")}</Typography.Title>
        {mayEdit && <Button onClick={() => open({ kind: "new" })}>{t("interaction.new")}</Button>}
      </div>
      {(state.filtered || (data?.total ?? 0) > (data?.page_size ?? 0)) && (
        <SearchField
          label={t("interactions.search")}
          value={state.filters.q}
          onSearch={(q) => state.filter({ q })}
        />
      )}
      <DataList<Interaction>
        query={interactions}
        state={state}
        empty={t("interactions.empty")}
        columns={[
          {
            title: t("interaction.when"),
            render: (_, one) => moment(one.happened_at),
          },
          {
            title: t("interaction.kind"),
            render: (_, one) => t(KINDS[one.kind]),
          },
          {
            title: t("interaction.contact"),
            render: (_, one) => one.contact_name ?? "–",
          },
          {
            title: t("interaction.text"),
            render: (_, one) => <div className="interactions__text">{one.text}</div>,
          },
          {
            title: t("log.person"),
            render: (_, { author_kind, author_name }) =>
              author_name ?? t(author_kind === "operator" ? "log.operator" : "log.system"),
          },
          ...(mayEdit
            ? [
                {
                  title: t("actions"),
                  render: (_: unknown, one: Interaction) => (
                    <RowActions
                      name={moment(one.happened_at)}
                      onEdit={() => open({ kind: "edit", interaction: one })}
                      onDelete={() => open({ kind: "delete", interaction: one })}
                    />
                  ),
                },
              ]
            : []),
        ]}
      />
      {dialog && dialog.kind !== "delete" && (
        <InteractionDialog
          customer={customer}
          interaction={dialog.kind === "edit" ? dialog.interaction : undefined}
          onSaved={onChanged}
          onClose={close}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={t("interaction.delete.title")}
          action={t("delete")}
          danger
          onConfirm={async () => {
            const { id, version } = dialog.interaction;
            const params = {
              path: { interaction_id: id },
              header: { "if-match": `"${version}"` },
            };
            onChanged(
              await send(api.DELETE("/api/v1/interactions/{interaction_id}", { params })),
              [],
            );
            close();
          }}
          onClose={close}
        >
          {t("term.delete.text")}
        </ConfirmDialog>
      )}
    </section>
  );
}
