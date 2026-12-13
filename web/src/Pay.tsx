import { Wallet, ArrowRight } from "lucide-react";
import { Link } from "react-router";
import type { Schema } from "./api";
import type { Props } from "./Evidence";
import { percent } from "./shared";
type Pay = Schema["Compensation"];
export function money(value: string | null, c: Pay, full = false) {
  if (value == null) return "Unavailable";
  if (!full && c.currency === "INR" && c.period === "annual")
    return (
      "₹" +
      (Number(value) / 100000).toLocaleString("en-IN", {
        maximumFractionDigits: 2,
      }) +
      " LPA"
    );
  return (
    c.currency +
    " " +
    Number(value).toLocaleString(c.currency === "INR" ? "en-IN" : "en-US", {
      maximumFractionDigits: 2,
    })
  );
}
function Range({ c }: { c: Pay }) {
  const span = Number(c.maximum) - Number(c.minimum);
  const pos = (v: string | null) =>
    span ? ((Number(v) - Number(c.minimum)) / span) * 100 : 50;
  const values = [c.minimum, c.p25, c.median, c.p75, c.maximum];
  return (
    <div className="range" role="group" aria-label="Salary distribution">
      <div className="track">
        <div
          style={{
            left: pos(c.p25) + "%",
            width: pos(c.p75) - pos(c.p25) + "%",
          }}
        />
        {values.map((v, i) => (
          <i key={i} style={{ left: pos(v) + "%" }} />
        ))}
      </div>
      <div
        className={
          values.every((v, i) => !i || pos(v) - pos(values[i - 1]) >= 16)
            ? "scale aligned"
            : "scale"
        }
      >
        {values.map((v, i) => (
          <div key={i} style={{ left: pos(v) + "%" }} tabIndex={0}>
            <small>{["Min", "P25", "Median", "P75", "Max"][i]}</small>
            <b>
              {money(v, c)
                .replace(" LPA", "")
                .replace(c.currency + " ", "")}
            </b>
            <span role="tooltip">
              {money(v, c, true)} · {c.period}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
export default function Compensation({
  b,
  inspect,
  compact = false,
}: Props & { compact?: boolean }) {
  const c = b.compensation;
  const conf = c.comparable.confidence;
  return (
    <section className="panel flow">
      <div className="row">
        <h2>
          <Wallet />
          Compensation
        </h2>
        {compact && (
          <Link to="?view=Compensation">
            Details <ArrowRight />
          </Link>
        )}
      </div>
      {c.median ? (
        <>
          <div className="row">
            <div>
              <small>Median advertised pay</small>
              <h3 className="value">{money(c.median, c)}</h3>
            </div>
            <div>
              <small>Average</small>
              <strong>{money(c.mean, c)}</strong>
            </div>
          </div>
          <p>
            {c.currency === "INR" && c.period === "annual"
              ? "INR in lakhs (LPA)"
              : c.currency}{" "}
            · {c.period} · {c.comparable.count} comparable ads
          </p>
          {c.p25 && c.p75 && (
            <>
              <Range c={c} />
              <p>
                Middle 50% ·{" "}
                <strong>
                  {money(c.p25, c)}
                  {Number(c.p25) !== Number(c.p75) && " – " + money(c.p75, c)}
                </strong>
              </p>
            </>
          )}
        </>
      ) : (
        <div className="scope">
          <h3>Too little comparable pay data</h3>
          <p>{c.explanation}</p>
        </div>
      )}
      {c.disclosure.count > 0 && (
        <button className="text" onClick={() => inspect(c.disclosure)}>
          {c.median ? (
            <>
              Pay disclosed in {c.disclosure.count} of{" "}
              {c.disclosure.denominator} ads ({percent(c.disclosure.percent)})
            </>
          ) : (
            "Inspect disclosed pay"
          )}
          <ArrowRight />
        </button>
      )}
      {!compact && (
        <>
          {c.median && (
            <>
              <div className="scope">
                <h3>Suggested hiring band</h3>
                <p>{b.recommendations.salary_band.value}</p>
              </div>
              <p>
                {conf.tag} confidence · {conf.reason}
              </p>
              <p>
                {c.comparable.count} comparable observations
                {c.basis && " · " + c.basis.replaceAll("_", " ")}. Statistics
                use advertised range midpoints, with the lowest and highest
                endpoints shown separately.
              </p>
            </>
          )}
          {c.observations.length > 0 && <h3>Individual observations</h3>}
          {c.observations.map((o, i) => (
            <button
              key={i}
              className="pick"
              onClick={() =>
                inspect({ label: "Salary evidence", ids: [o.posting_id] })
              }
            >
              <div>
                {o.display}
                {!o.currency && " · Currency unverified"}
                {o.period !== "unknown" && " · " + o.period}
                <small>
                  {b.postings[o.posting_id].employer || "Unnamed employer"} ·{" "}
                  {o.status}{" "}
                  {o.reason === "Pay period not verified" && c.explanation
                    ? ""
                    : o.reason}{" "}
                  {c.outlier_ids.includes(o.posting_id) && "· Outlier"}
                </small>
              </div>
              <ArrowRight />
            </button>
          ))}
        </>
      )}
    </section>
  );
}
