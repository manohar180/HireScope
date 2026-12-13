import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  ArrowRight,
  ArrowLeft,
  Search,
  Check,
  LoaderCircle,
} from "lucide-react";
import { active, api, useAction, type Job, type Schema } from "./api";
import { Consent, Problem, Loading } from "./shared";
import { lazy, Suspense } from "react";
const Report = lazy(() => import("./Report"));
const stages = [
  ["Understanding requirements", "interpret", "queued"],
  ["Preparing the search", "plan", "review", "choose", "approve"],
  ["Retrieving advertisements", "fetch"],
  ["Checking relevance", "classify", "reassess"],
  ["Analysing skills and salaries", "analyse"],
  ["Preparing the market brief", "report", "finish"],
];
function Progress({ job }: { job: Job }) {
  const stage = stages.findIndex((s) => s.includes(job.stage));
  return (
    <div role="status" className="flow">
      <h2>{job.message}</h2>
      {stages.map(([label], i) => (
        <div key={label} className={"step " + (stage === i ? "current" : "")}>
          {stage > i ? (
            <Check />
          ) : i === stage ? (
            <LoaderCircle className="animate-spin" />
          ) : (
            <span />
          )}
          {label}
        </div>
      ))}
    </div>
  );
}
type Pending = NonNullable<Job["pending"]>;
function Decision({
  p,
  job,
  resume,
}: {
  p: Pending;
  job: Job;
  resume: (answer: Schema["Resume"]["answer"]) => void;
}) {
  if (p.kind === "clarify")
    return (
      <form
        className="flow"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          resume({
            kind: p.kind,
            answers: Object.fromEntries(
              p.questions.map((q) => [
                q.field,
                String(data.get(q.field)).trim(),
              ]),
            ),
          });
        }}
      >
        <h2>Let’s narrow your search</h2>
        <p>
          These details help separate relevant openings from similar roles.
          {job.synthetic &&
            " This example covers Mechanical Engineer in Houston."}
        </p>
        {p.questions.map((q) => (
          <label key={q.field}>
            {q.prompt}
            <input
              name={q.field}
              required
              pattern=".*\S.*"
              maxLength={1000}
              defaultValue={
                job.synthetic
                  ? q.field === "occupation"
                    ? "Mechanical Engineer"
                    : "Houston"
                  : ""
              }
            />
          </label>
        ))}
        <button className="primary">
          Continue research <ArrowRight />
        </button>
      </form>
    );
  if (p.kind === "plan")
    return (
      <form
        className="flow"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          resume({
            kind: p.kind,
            approve: true,
            target: Number(f.get("target") || p.plan.target),
            variants: [0, ...f.getAll("variant").map(Number)],
          });
        }}
      >
        <h2>Review search plan</h2>
        <p>
          Choose which searches to include. Each request still needs your
          approval.
        </p>
        {p.plan.queries.map((q, i) => (
          <label key={i} className="block">
            <input
              type="checkbox"
              name="variant"
              value={i}
              disabled={!i || !p.editable.includes("variants")}
              defaultChecked
            />{" "}
            {q.title} · {q.location}, {q.country.toUpperCase()} · {q.days} days
          </label>
        ))}
        <label>
          Target advertisements
          <input
            type="number"
            required
            min={1}
            max={300}
            name="target"
            readOnly={!p.editable.includes("target")}
            defaultValue={p.plan.target}
          />
        </label>
        <button className="primary">
          Approve plan <ArrowRight />
        </button>
      </form>
    );
  const q = p.query;
  return (
    <div className="flow">
      <h2>{job.retrieved ? "Expand your search?" : "Approve this search"}</h2>
      <div className="scope">
        <strong>
          {q.title} · {q.location}, {q.country.toUpperCase()}
        </strong>
        <p>
          Last {q.days} days · Page {q.page} · Up to {q.size} advertisements
        </p>
      </div>
      <p>
        {job.retrieved
          ? "More ads may improve coverage of salaries and skills. "
          : ""}
        {p.reason}
      </p>
      <p>
        Approval allows one{" "}
        {job.synthetic
          ? "simulated search using synthetic advertisements"
          : "live Adzuna request"}
        .
        {!job.synthetic &&
          " Local allowance at proposal time was " +
            p.remaining +
            " requests. Check the provider balance separately."}
      </p>
      <div className="flex gap-3 flex-wrap">
        <button
          className="primary"
          type="button"
          onClick={() => resume({ kind: "provider", approve: true })}
        >
          <Search /> Approve one search
        </button>
        <button
          type="button"
          onClick={() => resume({ kind: "provider", approve: false })}
        >
          {job.retrieved ? "Finish with current results" : "Decline search"}
        </button>
      </div>
    </div>
  );
}
export default function Research({ id }: { id: string }) {
  const path = "/research/" + encodeURIComponent(id);
  const q = useQuery({
    queryKey: ["job", id],
    queryFn: () => api<Job>(path),
    refetchInterval: (q) =>
      q.state.data && active(q.state.data) && !q.state.error ? 2000 : false,
    refetchOnMount: "always",
  });
  const action = useAction();
  const s = q.data;
  if (!s)
    return q.isPending ? (
      <Loading />
    ) : (
      <div className="narrow">
        <Problem error={q.error} retry={q.refetch} />
        <Link to="/history">Back to history</Link>
      </div>
    );
  const revision = s.revision;
  const pending = s.pending;
  const ready = s.actions.includes("report");
  const retry = s.actions.includes("retry-analysis");
  const request = s.request;
  return (
    <>
      <div className="narrow">
        <Problem error={q.error} retry={q.refetch} />
        <Problem
          error={
            action.variables &&
            "revision" in action.variables.body &&
            action.variables.body.revision !== revision
              ? null
              : action.error
          }
          retry={() => {
            action.reset();
            void q.refetch();
          }}
        />
      </div>
      {(!ready || retry) && (
        <section className="narrow page flow">
          <Link to="/history">
            <ArrowLeft /> Research history
          </Link>
          <h1>{s.original}</h1>
          {request && (
            <p>
              {[
                request.seniority,
                request.occupation,
                request.location,
                request.arrangement,
                request.contract,
                request.employment,
                ...request.required_skills,
                ...request.constraints,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          )}
          <div className="panel flow">
            {!pending || s.retrieved ? (
              <div className="counts">
                {[
                  ["Retrieved", s.retrieved],
                  ["Relevant", s.confirmed],
                  ["Analysed", s.analysed],
                ].map(([label, n]) => (
                  <div key={label}>
                    <small>{label}</small>
                    <strong>{n}</strong>
                  </div>
                ))}
              </div>
            ) : null}
            <fieldset disabled={action.isPending} className="flow">
              {pending ? (
                <Decision
                  key={pending.interrupt_id}
                  p={pending}
                  job={s}
                  resume={(answer) =>
                    action.mutate({
                      path: path + "/resume",
                      body: {
                        revision,
                        interrupt_id: pending.interrupt_id,
                        answer,
                      },
                    })
                  }
                />
              ) : active(s) ? (
                <Progress job={s} />
              ) : (
                <>
                  <h2>{s.message}</h2>
                  {retry && (
                    <form
                      className="flow"
                      onSubmit={(e) => {
                        e.preventDefault();
                        action.mutate({
                          path: path + "/retry-analysis",
                          body: {
                            revision,
                            gemini_calls: Number(
                              new FormData(e.currentTarget).get("calls"),
                            ),
                          },
                        });
                      }}
                    >
                      <Consent retry />
                      <button className="primary">
                        Retry analysis with saved ads
                      </button>
                    </form>
                  )}
                  <Link to="/" state={{ edit: s.original }}>
                    Edit request <ArrowRight />
                  </Link>
                </>
              )}
              {action.isPending && <p role="status">Saving your decision…</p>}
              {s.actions.includes("cancel") && (
                <button
                  className="quiet"
                  onClick={() =>
                    action.mutate({
                      path: path + "/cancel",
                      body: { revision },
                    })
                  }
                >
                  Cancel research
                </button>
              )}
            </fieldset>
          </div>
        </section>
      )}
      {ready && (
        <Suspense fallback={<Loading />}>
          <Report job={s} key={revision} />
        </Suspense>
      )}
    </>
  );
}
