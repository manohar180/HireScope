import { useEffect, useRef, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { useMutation } from "@tanstack/react-query";
import { ArrowRight, History, X, LoaderCircle } from "lucide-react";
import {
  api,
  cache,
  live,
  useHistory,
  usePrefs,
  type Schema,
  Failure,
  disconnect,
} from "./api";
export function date(s: string) {
  return Number.isNaN(Date.parse(s))
    ? "Date unknown"
    : new Date(s).toLocaleDateString("en-GB", {
        month: "short",
        day: "numeric",
        year: "numeric",
        timeZone: "UTC",
      });
}
export function Problem({
  error,
  retry,
}: {
  error: Error | null;
  retry?: () => void;
}) {
  if (!error) return null;
  return (
    <div role="alert">
      {error instanceof Failure
        ? error.message
        : "Could not complete this action. Try again."}{" "}
      {error instanceof Failure && error.status === 401 ? (
        <button
          onClick={() => {
            sessionStorage.removeItem("demo");
            disconnect();
          }}
        >
          Reconnect
        </button>
      ) : (
        retry && (
          <button onClick={() => retry()} type="button">
            Try again
          </button>
        )
      )}
    </div>
  );
}
export const Loading = () => (
  <div className="flex items-center gap-2 justify-center py-8" role="status">
    <LoaderCircle className="animate-spin" /> Loading research…
  </div>
);
export function Modal({
  title,
  close,
  children,
  drawer = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      aria-label={title}
      className={drawer ? "drawer" : ""}
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <div className="row sticky top-0 bg-white z-10 py-4">
          <h2>{title}</h2>
          <button aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function HistoryList({ recent = false }: { recent?: boolean }) {
  const [params, set] = useSearchParams();
  const offset = recent ? 0 : Math.max(0, Number(params.get("offset")) || 0);
  const n = recent ? 3 : 10;
  const q = useHistory(offset, n + 1);
  if (recent && !q.data?.length) return null;
  return (
    <section className={recent ? "recent" : "wrap page flow"}>
      <div className="row">
        {recent ? (
          <>
            <h2>Recent research</h2>
            <Link to="/history">
              View history <ArrowRight />
            </Link>
          </>
        ) : (
          <h1>Research history</h1>
        )}
      </div>
      {!recent && (
        <p>
          {live()
            ? "Your saved research"
            : "Synthetic research saved for this browser tab"}
        </p>
      )}
      <Problem error={q.error} retry={q.refetch} />
      {q.isPending ? (
        <Loading />
      ) : (
        q.data && (
          <div className="panel list">
            {!q.data.length && (
              <div className="text-center py-10 flow">
                <History className="mx-auto" />
                <h2>No saved research here yet</h2>
                <Link to="/">
                  Start new research <ArrowRight />
                </Link>
              </div>
            )}
            {q.data.slice(0, n).map((s) => (
              <Link key={s.id} to={"/research/" + s.id}>
                <div className="grow">
                  {s.request?.occupation
                    ? [
                        [s.request.seniority, s.request.occupation]
                          .filter(Boolean)
                          .join(" "),
                        s.request.location,
                      ].join(" · ")
                    : s.original}
                  <small>
                    {date(s.created_at)} · {s.synthetic ? "Demo" : "Live"}
                  </small>
                </div>
                <span className={"badge " + s.status}>
                  {s.status === "waiting" ? "Needs input" : s.status}
                </span>
                <span className="hidden md:inline">
                  {s.pending
                    ? "Resume"
                    : s.actions.includes("report")
                      ? "Open report"
                      : "View"}
                </span>
                <ArrowRight />
              </Link>
            ))}
          </div>
        )
      )}
      {!recent && (
        <div className="row">
          {offset > 0 && (
            <button onClick={() => set({ offset: String(offset - n) })}>
              Previous
            </button>
          )}
          {q.data && q.data.length > n && (
            <button
              className="ml-auto"
              onClick={() => set({ offset: String(offset + n) })}
            >
              Next
            </button>
          )}
        </div>
      )}
    </section>
  );
}
export function Settings() {
  const q = usePrefs();
  const save = useMutation({
    mutationFn: (body: Schema["Preferences"]) =>
      api<Schema["Preferences"]>("/preferences", body),
    onSuccess: (data) => cache.setQueryData(["preferences"], data),
  });
  return (
    <div className="narrow flow">
      <h1>Preferences</h1>
      <Problem error={q.error} retry={q.refetch} />
      {q.isPending ? (
        <Loading />
      ) : (
        q.data && (
          <form
            className="panel flow"
            onChange={() => save.reset()}
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              save.mutate({
                currency: f.get(
                  "currency",
                ) as Schema["Preferences"]["currency"],
                review: f.has("review"),
              });
            }}
          >
            <fieldset disabled={save.isPending} className="flow">
              <label>
                Preferred currency
                <select name="currency" defaultValue={q.data.currency}>
                  {["", "INR", "USD", "CAD", "GBP", "EUR"].map((c) => (
                    <option key={c} value={c}>
                      {c || "Automatic"}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Reports keep the original advertised currency. No exchange rates
                are applied.
              </p>
              <label>
                <input
                  type="checkbox"
                  name="review"
                  defaultChecked={q.data.review}
                />{" "}
                Review search plan by default
              </label>
              <button className="primary">Save preferences</button>
              {save.isSuccess && <p role="status">Preferences saved.</p>}
              <Problem error={save.error} />
            </fieldset>
          </form>
        )
      )}
    </div>
  );
}
export function Consent({ retry = false }: { retry?: boolean }) {
  return live() ? (
    <div className="flow">
      <label>
        Maximum Gemini calls
        <input
          type="number"
          name="calls"
          min={retry ? 1 : 2}
          max="50"
          required
        />
      </label>
      <label>
        <input type="checkbox" required /> Authorise up to this many Gemini
        calls to{" "}
        {retry
          ? "analyse saved advertisements"
          : "interpret the request, select searches and assess advertisements"}{" "}
        and prepare this brief, including any output repairs. Check the
        available allowance first.
      </label>
    </div>
  ) : null;
}
