import { call, type components } from "@mrp/api-client";
import {
  DataList,
  ErrorAlert,
  known,
  ListFilters,
  PageHeader,
  QueryView,
  StatusTag,
  useErrorReasons,
  useListState,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Progress, Select, Space, Typography } from "antd";
import { useEffect, useId, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router";

import { IMPORTS, type ImportName } from "../../components/ImportButton";
import { save } from "../../components/saveFile";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./imports.css";

type Schemas = components["schemas"];
type Job = Schemas["ImportJob"];
type Row = Schemas["ImportRow"];

const LARGEST = 5 * 1024 * 1024;

/** The kind of the address, if there is one that this person may import. */
function useKind(): ImportName | undefined {
  const { kind = "" } = useParams();
  const { can } = useCompany();
  const name = known(IMPORTS, kind);
  if (!name) return undefined;
  const { resource } = IMPORTS[name];
  return can(`${resource}:create`) && can(`${resource}:update`) ? name : undefined;
}

/** PG-COM-05, first step: a file (FR-COM-15). */
export function NewImportPage() {
  const kind = useKind();
  const { path } = useCompany();
  return kind ? <Upload kind={kind} /> : <Navigate to={path("")} replace />;
}

function Upload({ kind }: { kind: ImportName }) {
  const t = useT();
  const { api, path } = useCompany();
  const navigate = useNavigate();
  const id = useId();
  const [tooLarge, setTooLarge] = useState(false);
  const upload = useSubmit(async (file: File) => {
    const body = { kind, file_name: file.name.slice(-200), content: await base64(file) };
    const job = await call(api.POST("/api/v1/imports", { body }));
    void navigate(path(`/import/${kind}/${job.id}`));
  });
  const template = useSubmit(async () => {
    const params = { path: { kind } };
    const request = api.GET("/api/v1/imports/kinds/{kind}/template", { params, parseAs: "blob" });
    save((await call(request)) as Blob, `${kind}.xlsx`);
  });
  return (
    <>
      <PageHeader title={t(IMPORTS[kind].title)} />
      <Typography.Paragraph>
        {t(kind === "stock" ? "import.rules.stock" : "import.rules")}
      </Typography.Paragraph>
      {kind === "boms" && <Typography.Paragraph>{t("import.rules.boms")}</Typography.Paragraph>}
      <Space direction="vertical" size={16}>
        <Button loading={template.pending} onClick={() => void template.run()}>
          {t("import.template")}
        </Button>
        <div>
          <label htmlFor={id} className="import-file">
            {t("import.choose")}
          </label>
          <input
            id={id}
            type="file"
            accept=".xlsx,.csv,.txt"
            disabled={upload.pending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = ""; // so that the same file can be chosen again
              setTooLarge(Boolean(file && file.size > LARGEST));
              if (file && file.size <= LARGEST) void upload.run(file);
            }}
          />
        </div>
        <Typography.Text
          type={tooLarge ? "danger" : "secondary"}
          role={tooLarge ? "alert" : undefined}
        >
          {t("import.limits")}
        </Typography.Text>
      </Space>
      <ErrorAlert error={(!tooLarge && upload.error) || template.error} />
    </>
  );
}

function base64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve((reader.result as string).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(new Error("the file cannot be read"));
    reader.readAsDataURL(file);
  });
}

/** PG-COM-05: columns, check, and run. */
export function ImportPage() {
  const kind = useKind();
  const { jobId = "" } = useParams();
  const { api, key, path } = useCompany();
  const query = useQuery({
    queryKey: key("imports", "one", jobId),
    queryFn: () =>
      call(api.GET("/api/v1/imports/{job_id}", { params: { path: { job_id: jobId } } })),
    enabled: kind !== undefined,
  });
  if (!kind) return <Navigate to={path("")} replace />;
  return (
    <QueryView query={query}>{(job) => <OneJob key={job.id} kind={kind} job={job} />}</QueryView>
  );
}

const active = ({ phase }: Job) => phase === "checking" || phase === "running";

function OneJob({ kind, job }: { kind: ImportName; job: Job }) {
  const t = useT();
  const { api, key, path } = useCompany();
  const queryClient = useQueryClient();
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false; // the step that is on its way is the last one
    };
  }, []);
  const params = { path: { job_id: job.id } };
  const show = (now: Job) => queryClient.setQueryData(key("imports", "one", job.id), now);

  /** One step after the other, until the phase is over or somebody leaves. */
  const work = useSubmit(async (begin?: () => Promise<Job>) => {
    let now = begin ? await begin() : job;
    show(now);
    while (active(now) && here.current) {
      now = await call(api.POST("/api/v1/imports/{job_id}/step", { params }));
      show(now);
    }
    void queryClient.invalidateQueries({ queryKey: key("imports", "rows", job.id) });
    // items, BOMs, prices … whatever has been read before
    if (now.phase === "done")
      void queryClient.invalidateQueries({ predicate: (one) => !one.queryKey.includes("imports") });
  });
  const { phase, counts } = job;
  const ready = (counts.created ?? 0) + (counts.changed ?? 0);
  return (
    <>
      <PageHeader title={t(IMPORTS[kind].title)} />
      <Typography.Paragraph>
        {job.file_name}
        {job.sheet && ` · ${t("import.sheet", { name: job.sheet })}`}
      </Typography.Paragraph>
      <ErrorAlert error={work.error} />
      {(phase === "new" || phase === "checked" || phase === "checking") && (
        <Mapping
          kind={kind}
          job={job}
          busy={work.pending}
          onCheck={(body) =>
            void work.run(() => call(api.POST("/api/v1/imports/{job_id}/check", { params, body })))
          }
        />
      )}
      {active(job) && (
        <div className="import-progress">
          <Typography.Text>
            {t(phase === "checking" ? "import.checking" : "import.running")}
          </Typography.Text>
          <Progress
            percent={Math.floor((100 * job.position) / Math.max(job.groups, 1))}
            status={work.pending ? "active" : "normal"}
          />
          {!work.pending && (
            <Button type="primary" onClick={() => void work.run()}>
              {t("import.continue")}
            </Button>
          )}
        </div>
      )}
      {(phase === "checked" || phase === "done") && (
        <>
          <Summary job={job} />
          <Space wrap className="import-actions">
            {phase === "checked" && (
              <Button
                type="primary"
                loading={work.pending}
                disabled={ready === 0}
                onClick={() =>
                  void work.run(() => call(api.POST("/api/v1/imports/{job_id}/run", { params })))
                }
              >
                {t("import.run", { n: ready })}
              </Button>
            )}
            <ResultButton job={job} />
            {phase === "done" && <Link to={path(IMPORTS[kind].list)}>{t("import.toList")}</Link>}
          </Space>
          <Rows job={job} />
        </>
      )}
    </>
  );
}

function Mapping(props: {
  kind: ImportName;
  job: Job;
  busy: boolean;
  onCheck: (body: { mapping: (string | null)[]; create_missing: boolean }) => void;
}) {
  const { kind, job, busy, onCheck } = props;
  const t = useT();
  const { api, key } = useCompany();
  const [mapping, setMapping] = useState(job.mapping);
  const [missing, setMissing] = useState(job.create_missing);
  const info = useQuery({
    queryKey: key("imports", "kind", kind),
    queryFn: () => call(api.GET("/api/v1/imports/kinds/{kind}", { params: { path: { kind } } })),
  });
  const columns = info.data?.columns ?? [];
  const identified = Boolean(info.data?.identifies && mapping.includes(info.data.identifies));
  const lacking = identified
    ? []
    : columns.filter((one) => one.required && !mapping.includes(one.key));
  const choose = (at: number, chosen: string | null) =>
    // each column once: another one that had it gives it away
    setMapping(mapping.map((one, n) => (n === at ? chosen : one === chosen ? null : one)));
  return (
    <section aria-label={t("import.columns")}>
      <Typography.Title level={2} className="import-title">
        {t("import.columns")}
      </Typography.Title>
      <Typography.Paragraph type="secondary">{t("import.columns.hint")}</Typography.Paragraph>
      <div className="import-table">
        <table>
          <thead>
            <tr>
              {job.header.map((title, at) => (
                <th key={at} scope="col">
                  <div>{title || t("import.column.n", { n: at + 1 })}</div>
                  <Select
                    aria-label={t("import.column.is", {
                      name: title || t("import.column.n", { n: at + 1 }),
                    })}
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    placeholder={t("import.column.none")}
                    disabled={busy}
                    value={mapping[at] ?? undefined}
                    onChange={(chosen?: string) => choose(at, chosen ?? null)}
                    options={columns.map((one) => ({
                      value: one.key,
                      label: one.title + (one.required ? " *" : ""),
                    }))}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {job.first_rows.map((cells, line) => (
              <tr key={line}>
                {cells.map((cell, at) => (
                  <td key={at}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(kind === "items" || kind === "stock") && (
        <Checkbox
          checked={missing}
          disabled={busy}
          onChange={(event) => setMissing(event.target.checked)}
        >
          {t(kind === "stock" ? "import.createMissing.locations" : "import.createMissing")}
        </Checkbox>
      )}
      {lacking.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={t("import.lacking", { names: lacking.map(({ title }) => title).join(", ") })}
        />
      )}
      <Button
        type={job.phase === "checked" ? "default" : "primary"}
        loading={busy && job.phase !== "checked"}
        disabled={busy || info.isPending || lacking.length > 0 || !mapping.some(Boolean)}
        onClick={() => onCheck({ mapping, create_missing: missing })}
      >
        {t(job.phase === "checked" ? "import.checkAgain" : "import.check")}
      </Button>
    </section>
  );
}

const STATUSES: Record<"created" | "changed" | "unchanged" | "refused", TextKey> = {
  created: "import.created",
  changed: "import.changed",
  unchanged: "import.unchanged",
  refused: "import.refused",
};
/** Before anything is written. */
const PLANNED: typeof STATUSES = {
  created: "import.created.planned",
  changed: "import.changed.planned",
  unchanged: "import.unchanged",
  refused: "import.refused",
};
const TONES = {
  created: "success",
  changed: "success",
  unchanged: "neutral",
  refused: "warning",
} as const;
const names = Object.keys(STATUSES) as (keyof typeof STATUSES)[];

function Summary({ job }: { job: Job }) {
  const t = useT();
  const texts = job.phase === "done" ? STATUSES : PLANNED;
  return (
    <section aria-label={t("import.summary")} role="status">
      <Typography.Title level={2} className="import-title">
        {t(job.phase === "done" ? "import.done" : "import.checked")}
      </Typography.Title>
      <dl className="import-summary">
        {names.map((name) => (
          <div key={name}>
            <dt>{t(texts[name])}</dt>
            <dd>{job.counts[name] ?? 0}</dd>
          </div>
        ))}
        {job.warnings > 0 && (
          <div>
            <dt>{t("import.warnings")}</dt>
            <dd>{job.warnings}</dd>
          </div>
        )}
      </dl>
      {job.phase === "checked" && (job.counts.refused ?? 0) > 0 && (
        <Typography.Paragraph type="secondary">{t("import.refused.hint")}</Typography.Paragraph>
      )}
    </section>
  );
}

function ResultButton({ job }: { job: Job }) {
  const t = useT();
  const { api } = useCompany();
  const { templates } = useErrorReasons();
  const download = useSubmit(async () => {
    const params = { path: { job_id: job.id } };
    const texts = job.phase === "done" ? STATUSES : PLANNED;
    const body = {
      number: t("import.result.number"),
      result: t("import.result.result"),
      reason: t("import.result.reason"),
      statuses: Object.fromEntries(names.map((name) => [name, t(texts[name])])),
      messages: templates(),
    };
    const request = api.POST("/api/v1/imports/{job_id}/result", { params, body, parseAs: "blob" });
    save((await call(request)) as Blob, `${job.file_name.replace(/\.\w+$/, "")} – result.xlsx`);
  });
  return (
    <>
      <Button loading={download.pending} onClick={() => void download.run()}>
        {t("import.result")}
      </Button>
      <ErrorAlert error={download.error} />
    </>
  );
}

const FILTERS = ["status"] as const;
const SHOWN = { ...STATUSES, warning: "import.warnings" } satisfies Record<string, TextKey>;

function Rows({ job }: { job: Job }) {
  const t = useT();
  const { api, key } = useCompany();
  const { text } = useErrorReasons();
  const state = useListState(FILTERS);
  const status = known(SHOWN, state.filters.status);
  const query = { page: state.page, status };
  const rows = useQuery({
    queryKey: key("imports", "rows", job.id, job.phase, JSON.stringify(query)),
    queryFn: () =>
      call(
        api.GET("/api/v1/imports/{job_id}/rows", {
          params: { path: { job_id: job.id }, query },
        }),
      ),
    select: (page) => ({
      ...page,
      items: page.items.map((row) => ({ ...row, id: String(row.line) })),
    }),
    placeholderData: keepPreviousData,
  });
  const texts = job.phase === "done" ? STATUSES : PLANNED;
  /** The cell that a problem is about, and what is wrong with it. */
  const said = (row: Row, { column, message_key, details }: Row["problems"][number]) => {
    const at = column ? job.mapping.indexOf(column) : -1;
    const reason = text(message_key, details);
    if (at < 0) return reason;
    const cell = row.cells[at];
    return `${job.header[at] || t("import.column.n", { n: at + 1 })}${cell ? ` “${cell}”` : ""}: ${reason}`;
  };
  return (
    <>
      <ListFilters state={state}>
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={status}
          onChange={(value?: string) => state.filter({ status: value })}
          options={Object.entries({ ...SHOWN, ...texts }).map(([value, name]) => ({
            value,
            label: t(name),
          }))}
        />
      </ListFilters>
      <DataList<Row & { id: string }>
        query={rows}
        state={state}
        empty={t("import.noRows")}
        columns={[
          { title: t("import.line"), dataIndex: "line" },
          {
            title: t("customer.status"),
            render: (_, row) =>
              row.status && <StatusTag tone={TONES[row.status]}>{t(texts[row.status])}</StatusTag>,
          },
          {
            title: t("log.record"),
            render: (_, row) =>
              [row.record_code, row.record_name].filter(Boolean).join(" ") ||
              row.cells.filter(Boolean).slice(0, 2).join(" · "),
          },
          {
            title: t("import.reason"),
            render: (_, row) =>
              row.problems.map((problem, n) => (
                <div key={n} className="import-reason">
                  {said(row, problem)}
                </div>
              )),
          },
        ]}
      />
    </>
  );
}
