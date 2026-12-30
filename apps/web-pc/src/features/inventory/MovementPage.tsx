import { call } from "@mrp/api-client";
import {
  dayFromToday,
  known,
  ListFilters,
  PageHeader,
  QueryView,
  useDecimal,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Table, Typography } from "antd";

import { DayFilter, dayIn } from "../../components/DayFilter";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { CURRENCY, REASONS, STOCK } from "./fields";
import "./inventory.css";
import { MoveList } from "./MoveList";

const FILTERS = ["since", "until", "reason"] as const;

/** PG-INV-06: what has changed the value of the stock, and the moves behind each sum (FR-INV-12). */
export function MovementPage() {
  const t = useT();
  const { api, key } = useCompany();
  const decimal = useDecimal();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const today = dayFromToday();
  const last = dayIn(filters.until) ?? today;
  const until = last > today ? today : last;
  const first = dayIn(filters.since) ?? `${until.slice(0, 7)}-01`;
  const since = first > until ? until : first;
  const reason = known(REASONS, filters.reason);
  const query = { since, until };
  const movement = useQuery({
    queryKey: key(STOCK, "movement", since, until),
    queryFn: () => call(api.GET("/api/v1/stock-movement", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const money = (text: string) => (text === "0" ? "–" : decimal(text, 2));
  return (
    <>
      <PageHeader title={t("movement")} />
      <ListFilters state={state}>
        <DayFilter
          label={t("log.since")}
          value={since}
          max={until}
          onChosen={(day) => filter({ since: day })}
        />
        <DayFilter
          label={t("log.until")}
          value={until}
          max={today}
          onChosen={(day) => filter({ until: day })}
        />
      </ListFilters>
      <QueryView query={movement}>
        {({ start, end, rows }) => (
          <Table
            className="movement"
            rowKey="reason"
            dataSource={rows}
            pagination={false}
            locale={{ emptyText: t("movement.none") }}
            columns={[
              {
                title: t("move.reason"),
                render: (_, row) => (
                  <Button
                    type="link"
                    aria-pressed={reason === row.reason}
                    onClick={() => filter({ reason: row.reason })}
                  >
                    {t(REASONS[row.reason])}
                  </Button>
                ),
              },
              {
                title: `${t("movement.in")} (${CURRENCY})`,
                align: "right",
                render: (_, { value_in }) => money(value_in),
              },
              {
                title: `${t("movement.out")} (${CURRENCY})`,
                align: "right",
                render: (_, { value_out }) => money(value_out),
              },
            ]}
            title={() => <Sum label={t("movement.start", { day: since })} value={start} />}
            footer={() => <Sum label={t("movement.end", { day: until })} value={end} />}
          />
        )}
      </QueryView>
      <section className="stock-section" aria-label={t("moves")}>
        <Typography.Title level={2}>
          {t("moves")}
          {reason && `: ${t(REASONS[reason])}`}
        </Typography.Title>
        <MoveList since={since} until={until} />
      </section>
    </>
  );
}

function Sum({ label, value }: { label: string; value: string }) {
  const decimal = useDecimal();
  return (
    <div className="movement__sum">
      <span>{label}</span>
      <strong>
        {decimal(value, 2)} {CURRENCY}
      </strong>
    </div>
  );
}
