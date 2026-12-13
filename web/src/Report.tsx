import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { BarChart, Bar, XAxis, YAxis } from "recharts";
import {
  ArrowRight,
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  Clock3,
  Download,
  Layers,
  MapPin,
  PenLine,
  Target,
  Wallet,
  ChartNoAxesCombined,
} from "lucide-react";
import { api, download, type Job, type Brief, type Schema } from "./api";
import { Problem, Loading, date, Modal, percent } from "./shared";
import Compensation, { money } from "./Pay";
import {
  Details,
  Drawer,
  Evidence,
  type Selection,
  type Props,
} from "./Evidence";
const sections = [
  "Overview",
  "Compensation",
  "Skills",
  "Employers",
  "Evidence",
  "Research details",
];
const groups: Record<string, string> = {
  qualification: "Education",
  experience: "Experience",
  certification: "Certifications and licences",
  responsibility: "Responsibilities",
};
function Ranking({
  b,
  inspect,
  employers = false,
  compact = false,
  kind,
}: Props & { employers?: boolean; compact?: boolean; kind?: string }) {
  const [all, show] = useState(false);
  const rows = employers
    ? b.employers
    : b.skills.filter((s) => (kind ? s.kind === kind : !groups[s.kind]));
  const title = employers ? "Employers" : kind ? groups[kind] : "Skills";
  const limit = compact ? 5 : 10;
  return (
    <section className={"panel flow " + (employers ? "employers" : "skills")}>
      <div className="row">
        <h2>
          {employers ? <Building2 /> : <Layers />}
          {compact ? (employers ? "Top employers" : "Leading skills") : title}
        </h2>
        {compact && (
          <Link to={"?view=" + title}>
            Details <ArrowRight />
          </Link>
        )}
      </div>
      <p>
        {employers
          ? "Share of " +
            b.coverage.confirmed +
            " relevant ads. Unnamed employers are excluded from ranking."
          : "Share of " +
            b.coverage.confirmed +
            " confirmed ads mentioning each " +
            (kind ? "requirement" : "skill") +
            "."}
      </p>
      {!rows.length && (
        <p className="scope">
          No verified {title.toLowerCase()} in this sample. Check the
          advertisements before setting requirements.
        </p>
      )}
      {rows.slice(0, all ? undefined : limit).map((r, i) => (
        <button className="rank" key={i} onClick={() => inspect(r)}>
          <span>
            {r.label}
            {!compact &&
              !employers &&
              b.recommendations.skills.some((a) => a.value === r.label) && (
                <small className="priority">Priority</small>
              )}
          </span>
          <div aria-hidden="true">
            <BarChart
              responsive
              width="100%"
              height={12}
              layout="vertical"
              data={[r]}
              margin={{ top: 0, left: 0, right: 0, bottom: 0 }}
              accessibilityLayer={false}
            >
              <XAxis type="number" domain={[0, 100]} hide />
              <YAxis type="category" hide />
              <Bar
                dataKey="percent"
                barSize={8}
                isAnimationActive={false}
                fill={employers ? "#178773" : "#635be4"}
                radius={5}
                background={{ fill: "#edf0f6", radius: 5 }}
              />
            </BarChart>
          </div>
          <span>
            {r.count} {r.count === 1 ? "ad" : "ads"}
          </span>
          <strong>{percent(r.percent)}</strong>
        </button>
      ))}
      {!compact && rows.length > limit && (
        <button onClick={() => show(!all)}>
          {all ? "Show fewer" : "Show all " + title.toLowerCase()}
        </button>
      )}
    </section>
  );
}
function Advice({ b, inspect }: Props) {
  const a = b.recommendations;
  const item = (x: Schema["Advice"]) =>
    x.ids.length ? (
      <button
        key={x.value}
        className="text"
        onClick={() => inspect({ ...x, label: x.value })}
      >
        {x.value}
      </button>
    ) : (
      x.value
    );
  return (
    <section className="panel flow">
      <h2>
        <Target />
        Hiring recommendations
      </h2>
      <div className="grid gap-5 md:grid-cols-3">
        <div>
          <small>Suggested title</small>
          {item(a.title)}
        </div>
        <div>
          <small>Suggested salary band</small>
          {item(a.salary_band)}
        </div>
        <div>
          <small>Priority skills</small>
          <div className="flex flex-wrap gap-3">
            {a.skills.length
              ? a.skills.map(item)
              : "Insufficient repeated evidence"}
          </div>
        </div>
      </div>
      <h3>Next steps</h3>
      <ul className="list-disc pl-5">
        {a.next_steps.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </section>
  );
}
function Overview(props: Props) {
  const { b, inspect } = props;
  const c = b.compensation,
    o = b.outlook;
  const metrics = [
    [BriefcaseBusiness, "Relevant ads", b.demand.count, b.demand],
    [
      Building2,
      "Named employers",
      b.named_employers,
      { label: "Named employers", ids: b.employers.flatMap((e) => e.ids) },
    ],
    [Wallet, "Median pay", money(c.median, c), c.comparable],
    [Clock3, "Last 7 days", b.recent.count + " ads", b.recent],
    [
      ChartNoAxesCombined,
      "Pay disclosure",
      percent(c.disclosure.percent),
      c.disclosure,
    ],
  ] as const;
  return (
    <div className="flow">
      <div className="panel overview">
        <div className="summary">
          <div>
            <h2>Market summary</h2>
            <p>{b.summary.join(" ")}</p>
          </div>
          <button
            className="outlook"
            onClick={() =>
              inspect({
                ...b.demand,
                label: "Hiring outlook",
                confidence: o.confidence,
              })
            }
          >
            <small>Hiring outlook</small>
            <span
              className={
                "badge " +
                (o.category === "Favourable" ? "completed" : "waiting")
              }
            >
              {o.category}
            </span>{" "}
            <b>{o.confidence.tag} confidence</b>
            <p>{o.reason} Candidate supply is unknown.</p>
          </button>
        </div>
        <div className="metrics">
          {metrics.map(([Icon, label, value, f]) => (
            <button key={label} onClick={() => inspect(f)}>
              <small>
                <Icon />
                {label}
              </small>
              <strong>{value}</strong>
            </button>
          ))}
        </div>
      </div>
      <div className="grid lg:grid-cols-2 gap-5">
        <Compensation {...props} compact />
        <Ranking {...props} compact />
      </div>
      <Ranking {...props} employers compact />
      <Advice {...props} />
    </div>
  );
}
export default function Report({
  job,
  retryAnalysis,
}: {
  job: Job;
  retryAnalysis: React.ReactNode;
}) {
  const [params] = useSearchParams();
  const view = params.get("view") || "Overview";
  const [selected, inspect] = useState<Selection>();
  const [open, set] = useState(false);
  const q = useQuery({
    queryKey: ["report", job.id, job.revision],
    queryFn: () => api<Brief>("/research/" + job.id + "/report"),
    staleTime: Infinity,
  });
  const save = useMutation({
    mutationFn: (format: "json" | "markdown") =>
      download(job.id, job.original, format),
  });
  const b = q.data;
  if (!b)
    return q.isPending ? (
      <Loading />
    ) : (
      <div className="narrow">
        <Problem error={q.error} retry={q.refetch} />
      </div>
    );
  const props = { b, inspect };
  return (
    <div className="wrap page report">
      <div className="row">
        <div>
          <h1 className="capitalize">
            {b.request.seniority} {b.request.occupation}
          </h1>
          <div className="meta">
            <span>
              <MapPin />
              <span className="capitalize">{b.request.location}</span>
            </span>
            <span>
              <CalendarDays />
              {date(b.as_of)}
            </span>
            <span>
              {date(b.window_start)} – {date(b.as_of)}
            </span>
            <span>
              {b.provenance === "synthetic" ? "Synthetic demo" : "Adzuna"}
            </span>
          </div>
        </div>
        <div className="flex gap-2">
          <Link className="button" to="/" state={{ edit: b.original }}>
            <PenLine />
            Edit request
          </Link>
          <button className="primary" onClick={() => set(true)}>
            <Download />
            Export
          </button>
        </div>
      </div>
      <nav aria-label="Report sections">
        {sections.map((t) => (
          <Link
            className={view === t ? "active" : ""}
            key={t}
            to={"?view=" + t}
          >
            {t}
          </Link>
        ))}
      </nav>
      {retryAnalysis ? (
        <div className="caution">
          Partial analysis · Findings use verified evidence from{" "}
          {b.coverage.confirmed} confirmed ads.{" "}
          {view !== "Research details" && (
            <Link to="?view=Research+details">Review details</Link>
          )}
          {retryAnalysis}
        </div>
      ) : (
        b.limitations.length > 0 &&
        b.limitations[0] !== b.compensation.explanation &&
        view !== "Research details" && (
          <div className="caution">
            Limited evidence · {b.limitations[0]}{" "}
            <Link to="?view=Research+details">Review details</Link>
          </div>
        )
      )}
      {view === "Compensation" ? (
        <Compensation {...props} />
      ) : view === "Skills" ? (
        <div className="flow">
          <Ranking {...props} />
          {Object.keys(groups).map((k) => (
            <Ranking key={k} kind={k} {...props} />
          ))}
        </div>
      ) : view === "Employers" ? (
        <Ranking employers {...props} />
      ) : view === "Evidence" ? (
        <Evidence {...props} />
      ) : view === "Research details" ? (
        <Details b={b} />
      ) : (
        <Overview {...props} />
      )}
      {selected && (
        <Drawer b={b} s={selected} close={() => inspect(undefined)} />
      )}
      {open && (
        <Modal title="Export market brief" close={() => set(false)}>
          <Problem error={save.error} />
          {save.isSuccess && <p role="status">Download started.</p>}
          {(["markdown", "json"] as const).map((f) => (
            <button
              key={f}
              disabled={save.isPending}
              className="pick"
              onClick={() => save.mutate(f)}
            >
              <Download />
              {save.isPending && save.variables === f
                ? "Preparing…"
                : "Download " + (f === "json" ? "JSON" : "Markdown")}
            </button>
          ))}
        </Modal>
      )}
    </div>
  );
}
