import { useState } from "react";
import { ArrowUpRight, ChevronRight } from "lucide-react";
import type { Brief, Schema } from "./api";
import { Modal, date } from "./shared";
export type Selection = {
  label: string;
  ids: string[];
  confidence?: Schema["Confidence"];
  examples?: Schema["Skill"]["examples"];
};
export type Props = { b: Brief; inspect: (s: Selection) => void };
export function source(url: string) {
  try {
    const link = new URL(url);
    return ["http:", "https:"].includes(link.protocol) ? link.href : undefined;
  } catch {
    return undefined;
  }
}
export function Drawer({
  b,
  s,
  close,
}: {
  b: Brief;
  s: Selection;
  close: () => void;
}) {
  return (
    <Modal drawer title={s.label} close={close}>
      <p>
        {s.ids.length} supporting {s.ids.length === 1 ? "ad" : "ads"}
      </p>
      {s.confidence && (
        <p>
          {s.confidence.tag} confidence · {s.confidence.reason}
        </p>
      )}
      {s.ids.map((id) => {
        const p = b.postings[id],
          d = b.decisions[id],
          link = source(p.url),
          mention = s.examples?.[id];
        return (
          <article className="posting" key={id}>
            <h3>{p.title}</h3>
            <p>
              {p.employer || "Unnamed employer"} · {p.location} ·{" "}
              {date(p.created)}
            </p>
            {mention && (
              <blockquote>
                {mention.demand} ·{" "}
                {mention.field === "description"
                  ? p.description
                  : mention.excerpt}
              </blockquote>
            )}
            {mention?.field !== "description" && p.description && (
              <p>{p.description}</p>
            )}
            {b.compensation.observations
              .filter((o) => o.posting_id === id)
              .map((o, i) => (
                <p key={i}>
                  {o.display}
                  {!o.currency && " · Currency unverified"} ·{" "}
                  {o.period === "unknown" ? "Period unverified" : o.period} ·{" "}
                  {o.status}{" "}
                  {o.reason === "Pay period not verified" ? "" : o.reason}
                </p>
              ))}
            {(p.salary_min || p.salary_max) &&
            !b.compensation.observations.some(
              (o) => o.posting_id === id && o.source === "structured",
            ) ? (
              <p>
                Source fields · {p.currency}{" "}
                {Number(p.salary_min || p.salary_max).toLocaleString(
                  p.currency === "INR" ? "en-IN" : "en-US",
                )}
                {p.salary_min &&
                  p.salary_max &&
                  Number(p.salary_min) !== Number(p.salary_max) &&
                  " – " +
                    Number(p.salary_max).toLocaleString(
                      p.currency === "INR" ? "en-IN" : "en-US",
                    )}{" "}
                · {p.period} {p.predicted && " · Predicted"}
              </p>
            ) : null}
            {d && (
              <small>
                {d.status} · {d.reason}
              </small>
            )}
            {link && (
              <a href={link} target="_blank" rel="noopener noreferrer">
                Source advertisement <ArrowUpRight />
              </a>
            )}
          </article>
        );
      })}
    </Modal>
  );
}
export function Evidence({ b, inspect }: Props) {
  const [filter, set] = useState("confirmed");
  const rows = Object.values(b.postings).filter(
    (p) => !filter || b.decisions[p.id]?.status === filter,
  );
  return (
    <section className="panel flow">
      <div className="row">
        <h2>Advertisement evidence</h2>
        <select
          aria-label="Relevance"
          value={filter}
          onChange={(e) => set(e.target.value)}
        >
          {["confirmed", "uncertain", "irrelevant", "unanalysed", ""].map(
            (f) => (
              <option value={f} key={f}>
                {f || "All unique ads"}
              </option>
            ),
          )}
        </select>
      </div>
      {rows.length === 0 && (
        <p>No advertisements in this group. Choose another category.</p>
      )}
      {rows.map((p) => (
        <button
          className="pick"
          key={p.id}
          onClick={() => inspect({ label: "Advertisement", ids: [p.id] })}
        >
          <div>
            {p.title}
            <small>
              {p.employer || "Unnamed employer"} · {p.location} ·{" "}
              {date(p.created)}
            </small>
          </div>
          <ChevronRight />
        </button>
      ))}
    </section>
  );
}
export function Details({ b }: Pick<Props, "b">) {
  const r = b.request;
  return (
    <div className="flow">
      <section className="panel flow">
        <h2>Research scope</h2>
        <p>{b.original}</p>
        {b.exchanges.map((e, i) => (
          <div key={i}>
            <strong>{e.question.prompt}</strong>
            <p>{e.answer}</p>
          </div>
        ))}
        <p>
          {[
            r.seniority,
            r.occupation,
            r.location,
            r.country.toUpperCase(),
            r.employment,
            r.contract,
            r.arrangement,
            ...r.required_skills,
            ...r.constraints,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <h3>Search history</h3>
        {b.history.map(({ query: q, reason, status, received }, i) => (
          <div key={i}>
            {q.title} · {q.location} · {q.days} days · Page {q.page}
            <p>
              {reason} · {status} · {received} returned
            </p>
          </div>
        ))}
        <div className="counts">
          {Object.entries(b.coverage).map(([k, v]) => (
            <div key={k}>
              <small>
                {k === "skill_assessed"
                  ? "Model skill assessments"
                  : k === "source_checked"
                    ? "Source text checks"
                    : k.replaceAll("_", " ")}
              </small>
              <strong>{v}</strong>
            </div>
          ))}
        </div>
      </section>
      <section className="panel flow">
        <h2>Method and limitations</h2>
        <p>
          {b.provenance === "synthetic" ? "Synthetic demonstration" : "Adzuna"}{" "}
          · {date(b.window_start)} – {date(b.as_of)}
        </p>
        <p>
          Market confidence · {b.market_confidence.tag}.{" "}
          {b.market_confidence.reason}
        </p>
        <p>
          Counts reflect unique advertisements. Recent activity covers seven
          days. The outlook uses named employers and recent advertising as
          indicators of competition.
        </p>
        {[...b.limitations, ...b.assumptions].map((l, i) => (
          <p key={i}>{l}</p>
        ))}
      </section>
    </div>
  );
}
