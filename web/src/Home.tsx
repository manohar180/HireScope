import { useState, useRef } from "react";
import { useLocation, useNavigate } from "react-router";
import {
  ArrowRight,
  ArrowUpRight,
  Search,
  SlidersHorizontal,
  ChevronDown,
  MapPin,
} from "lucide-react";
import { live, useAction, usePrefs, type Schema } from "./api";
import { HistoryList, Modal, Problem, Consent } from "./shared";
import { City, Mesh } from "./Art";
type Example = [Schema["Start"]["case"], string, string, string?];
const examples: Example[] = [
  ["software", "Senior Software Engineer", "Bengaluru"],
  ["nurse", "Registered Nurse", "Toronto"],
  ["mechanical", "Mechanical Engineer", "Houston"],
  ["analyst", "Data Analyst", "Bengaluru"],
  ["ambiguous", "Engineer", "Texas", "Clarify role"],
  ["deployed", "Forward Deployed Engineer", "Bengaluru"],
  ["driver", "Truck Driver", "Dallas"],
  ["niche", "Organ Builder", "London", "Sparse pay"],
  ["empty", "Marine Biologist", "London", "No matches"],
  ["recovery", "Senior Software Engineer", "Bengaluru", "Retry analysis"],
  ["large", "Senior Software Engineer", "Bengaluru", "250 ads"],
];
const label = (e: Example) => e[1] + " in " + e[2];
const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/bangalore/g, "bengaluru")
    .replace(/\bin\b|[,—–-]/g, " ")
    .trim()
    .replace(/\s+/g, " ");
export const match = (text: string) =>
  examples.find((e) => norm(label(e)) === norm(text));
export default function Home() {
  const navigate = useNavigate();
  const { state } = useLocation();
  const [text, setText] = useState<string>(state?.edit || "");
  const [choice, choose] = useState<Example>();
  const [more, show] = useState(false);
  const [options, toggle] = useState(false);
  const [error, warn] = useState("");
  const [review, check] = useState<boolean>();
  const [target, setTarget] = useState(live() ? "30" : "8");
  const prefs = usePrefs();
  const action = useAction((job) => navigate("/research/" + job.id));
  const input = useRef<HTMLTextAreaElement>(null);
  function select(e: Example) {
    choose(e);
    if (!live()) setTarget(e[0] === "large" ? "250" : "8");
    setText(label(e));
    warn("");
    show(false);
    requestAnimationFrame(() => input.current?.focus());
  }
  return (
    <>
      <Mesh />
      <div className="home wrap">
        <section className="intro">
          <h1>
            Understand your hiring market<span>.</span>
          </h1>
          <p>
            Explore hiring demand, salaries and the skills employers are looking
            for.
          </p>
        </section>
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            if (action.isPending) return;
            const example = choice || match(text);
            if (!text.trim() || (!example && !live())) {
              warn(
                !text.trim()
                  ? "Enter a role and location to start."
                  : "This demo supports the example searches only. Choose one below or browse all examples.",
              );
              input.current?.focus();
              return;
            }
            warn("");
            action.mutate({
              path: "/research",
              body: {
                case: live() ? "live" : example![0],
                original: live() ? text.trim() : label(example!),
                gemini_calls: Number(
                  new FormData(e.currentTarget).get("calls"),
                ),
                review,
                target: Number(target),
              },
            });
          }}
        >
          <fieldset disabled={action.isPending}>
            <div className="flex gap-3">
              <Search />
              <textarea
                ref={input}
                aria-label="Role and location"
                rows={2}
                maxLength={2000}
                placeholder="Senior Software Engineer in Bengaluru"
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  choose(undefined);
                  warn("");
                }}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
              />
            </div>
            {choice?.[3] && <small>Demo scenario · {choice[3]}</small>}
            <div className="flow py-2" hidden={!options}>
              <label>
                <input
                  type="checkbox"
                  checked={review ?? prefs.data?.review ?? false}
                  onChange={(e) => check(e.target.checked)}
                />{" "}
                Review search plan
              </label>
              <label>
                Target advertisements
                <input
                  type="number"
                  onInvalid={() => toggle(true)}
                  required
                  min="1"
                  max="300"
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                />
              </label>
            </div>
            <Consent />
            {error && <div role="alert">{error}</div>}
            <Problem error={action.error} />
            <div className="row">
              <button
                type="button"
                className="quiet"
                aria-expanded={options}
                onClick={() => toggle(!options)}
              >
                <SlidersHorizontal />
                <span>
                  <span className="hidden sm:inline">Search </span>options
                </span>
                <ChevronDown />
              </button>
              <button className="primary">
                {action.isPending ? "Submitting…" : "Research market"}{" "}
                <ArrowRight />
              </button>
            </div>
          </fieldset>
        </form>
        {!live() && (
          <p className="note">
            This demo uses synthetic data. Choose an example or type a supported
            search.
          </p>
        )}
        <section className="gallery">
          <div className="row">
            <h2>Example searches</h2>
            <button className="text" onClick={() => show(true)}>
              View all examples <ArrowRight />
            </button>
          </div>
          <div className="grid md:grid-cols-3 gap-4">
            {examples.slice(0, 3).map((e, i) => (
              <button
                className={"example city" + i}
                key={e[0]}
                onClick={() => select(e)}
              >
                <strong>{e[1]}</strong>
                <span>
                  <MapPin />
                  {e[2]}
                </span>
                <ArrowUpRight />
                <City index={i} />
              </button>
            ))}
          </div>
        </section>
        <HistoryList recent />
        {more && (
          <Modal title="Example searches" close={() => show(false)}>
            {examples
              .filter((e) => !live() || !e[3])
              .map((e) => (
                <button className="pick" key={e[0]} onClick={() => select(e)}>
                  {label(e)} {e[3] && <small>{e[3]}</small>}
                  <ArrowUpRight />
                </button>
              ))}
          </Modal>
        )}
      </div>
    </>
  );
}
