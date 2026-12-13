import { StrictMode, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Routes,
  Route,
  NavLink,
  Link,
  useLocation,
  useNavigate,
  useParams,
} from "react-router";
import { QueryClientProvider, useMutation } from "@tanstack/react-query";
import { History, Settings2, SquarePen, FlaskConical } from "lucide-react";
import "@fontsource-variable/geist/index.css";
import "./style.css";
import { cache, live, connect, disconnect, demoOnly } from "./api";
import { HistoryList, Settings, Problem } from "./shared";
import Home from "./Home";
import Research from "./Research";
function Operator() {
  const navigate = useNavigate();
  const auth = useMutation({
    mutationFn: connect,
    onSuccess: () =>
      navigate(location.pathname === "/operator" ? "/" : location.pathname, {
        replace: true,
      }),
  });
  return (
    <form
      className="panel narrow flow"
      onSubmit={(e) => {
        e.preventDefault();
        auth.mutate(String(new FormData(e.currentTarget).get("token")));
      }}
    >
      <h1>Private workspace</h1>
      <label>
        Operator token
        <input type="password" autoComplete="off" name="token" required />
      </label>
      <p>
        Available to authorised operators on a trusted installation. Access ends
        on refresh.
      </p>
      <Problem error={auth.error} />
      <button className="primary" disabled={auth.isPending}>
        Connect
      </button>{" "}
      <button type="button" onClick={disconnect}>
        Return to demo
      </button>
    </form>
  );
}
function Thread() {
  const { id } = useParams();
  return <Research id={id!} key={id} />;
}
function App() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  if (
    !demoOnly &&
    !live() &&
    (pathname === "/operator" || sessionStorage.getItem("privateMode"))
  )
    return <Operator />;
  return (
    <>
      <header>
        <div className="wrap flex items-center justify-between">
          <Link className="brand" to="/">
            <img src="/mark.svg" width="33" alt="" />
            HireScope
          </Link>
          <nav>
            <NavLink to="/">
              <SquarePen />
              New research
            </NavLink>
            <NavLink to="/history">
              <History />
              Research history
            </NavLink>
          </nav>
          <div className="tools flex items-center gap-4">
            {live() ? (
              <button onClick={disconnect}>Live · Sign out</button>
            ) : (
              <span className="mode">
                <FlaskConical />
                Demo workspace
              </span>
            )}
            <NavLink
              aria-label="Preferences"
              title="Preferences"
              to="/settings"
            >
              <Settings2 />
            </NavLink>
          </div>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/research/:id" element={<Thread />} />
          <Route path="/history" element={<HistoryList />} />
          <Route path="/settings" element={<Settings />} />
          <Route
            path="*"
            element={
              <div className="narrow">
                <h1>Page unavailable</h1>
                <Link to="/">Start new research</Link>
              </div>
            }
          />
        </Routes>
      </main>
      <footer>Hiring decisions, backed by evidence.</footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={cache}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
