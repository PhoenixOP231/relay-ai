import { ArrowRight, Eye, EyeOff, LoaderCircle, Moon, Sun } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Brand, Landscape } from "./Art";
import { api, errorText, fetchState, openWorkspace, type State, type Workspace } from "./api";
import "./style.css";

const Chat = lazy(() => import("./Chat"));

function Auth({
  registration,
  first,
  refresh,
}: {
  registration: boolean;
  first?: boolean;
  refresh: () => Promise<void>;
}) {
  const [register, setRegister] = useState(registration && !!first);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <main className="auth">
      <div className="auth-art">
        <Brand />
        <div>
          <Landscape />
          <p>
            Bring your tools into
            <br />
            one conversation.
          </p>
        </div>
      </div>
      <div className="auth-form">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            setError("");
            setBusy(true);
            try {
              await api(
                register ? "register" : "login",
                Object.fromEntries(new FormData(e.currentTarget)),
              );
              await refresh();
            } catch (e) {
              setError(errorText(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          <h1>{register ? "Create account" : "Sign in to Relay"}</h1>
          <p className="sub">
            {register
              ? "Choose a username and a secure password."
              : "Enter your details to open your workspace."}
          </p>
          <label>
            Username
            <input
              name="username"
              type="text"
              required
              maxLength={80}
              pattern="[a-zA-Z0-9_@.+\-]+"
              title="Use letters, numbers, underscores, periods, plus signs, hyphens or @."
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
            />
          </label>
          <div className="pass">
            <label>
              Password
              <input
                name="password"
                type={show ? "text" : "password"}
                required
                minLength={register ? 12 : 1}
                maxLength={256}
                autoComplete={register ? "new-password" : "current-password"}
              />
            </label>
            <button
              type="button"
              className="icon"
              onClick={() => setShow(!show)}
              aria-label={show ? "Hide password" : "Show password"}
            >
              {show ? <EyeOff /> : <Eye />}
            </button>
          </div>
          {register && <small>Use at least 12 characters.</small>}
          {error && <div role="alert">{error}</div>}
          <button type="submit" className="primary" disabled={busy}>
            {register ? "Create account" : "Sign in"}
            {busy ? <LoaderCircle className="spin" /> : <ArrowRight />}
          </button>
          {registration && (
            <p className="switch">
              {register ? "Already registered?" : "New to Relay?"}{" "}
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => {
                  setRegister(!register);
                  setShow(false);
                  setError("");
                }}
              >
                {register ? "Sign in" : "Create account"}
              </button>
            </p>
          )}
        </form>
      </div>
    </main>
  );
}

function App() {
  const [state, setState] = useState<State | Workspace>();
  const [error, setError] = useState("");
  const [dark, setDark] = useState(localStorage.getItem("relay-theme") === "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("relay-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    openWorkspace()
      .then(setState)
      .catch((e) => setError(errorText(e)));
  }, []);
  const refresh = async () => setState(await fetchState());
  const theme = (
    <button
      type="button"
      className="icon theme"
      aria-label={dark ? "Use light theme" : "Use dark theme"}
      title={dark ? "Light theme" : "Dark theme"}
      onClick={() => setDark(!dark)}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
  const loading = (
    <div className="loading">
      <LoaderCircle className="spin" />
      Opening Relay…
    </div>
  );
  if (error)
    return (
      <div className="loading">
        <p role="alert">{error}</p>
        <button type="button" onClick={() => location.reload()}>
          Try again
        </button>
      </div>
    );
  if (!state) return loading;
  if (!("chats" in state))
    return (
      <>
        {theme}
        <Auth registration={state.registration} first={state.first_visit} refresh={refresh} />
      </>
    );
  return (
    <Suspense fallback={loading}>
      <Chat
        key={state.user}
        state={state}
        refresh={refresh}
        theme={theme}
        dark={dark}
        setDark={setDark}
      />
    </Suspense>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
