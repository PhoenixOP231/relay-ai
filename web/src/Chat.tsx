import {
  ArrowUp,
  Brain,
  Cable,
  Calculator,
  Check,
  ChevronDown,
  CirclePlus,
  Clock3,
  Copy,
  Download,
  FileText,
  KeyRound,
  Layers,
  ListFilter,
  LoaderCircle,
  LogOut,
  Menu,
  MessageSquare,
  PanelLeft,
  Paperclip,
  Plus,
  Search,
  Settings2,
  Square,
  Trash2,
  Unplug,
  Workflow,
  Wrench,
  X,
} from "lucide-react";
import { lazy, memo, type ReactNode, Suspense, useEffect, useRef, useState } from "react";
import { Brand, Landscape } from "./Art";
import {
  type Approval,
  api,
  browseModels,
  download,
  efforts,
  errorText,
  type Message,
  type ModelSetup,
  run,
  type Workspace,
} from "./api";
import { Modal } from "./Modal";
import logo from "./relay.svg";

const Markdown = lazy(() => import("./Markdown"));
const Manage = lazy(() => import("./Manage"));

type Page = "MCP servers" | "Memory" | "Settings" | "Search chats";
const starters = [
  { label: "Analyze a file", icon: FileText, text: "Analyze this file" },
  { label: "Calculate", icon: Calculator, text: "Calculate (128 + 47) * 12" },
  { label: "Check UTC", icon: Clock3, text: "What time is it in UTC?" },
  { label: "List tools", icon: Wrench, text: "List connected tools" },
];
const Response = memo(function Response({
  message,
  streaming,
  metrics,
}: {
  message: Message;
  streaming: boolean;
  metrics: boolean;
}) {
  const [copied, setCopied] = useState(false);
  if (message.role === "user")
    return (
      <div className="user-message">
        {message.file && (
          <small>
            <Paperclip />
            {message.file}
          </small>
        )}
        {message.text}
      </div>
    );
  const plain = <div className="plain">{message.text}</div>;
  return (
    <article>
      <strong className="byline">
        <img width={20} height={20} alt="" src={logo} />
        Relay
      </strong>
      {message.events.map((event, i) => {
        if (event.type === "done") return null;
        if (
          event.status === "running" &&
          message.events
            .slice(i + 1)
            .some(
              (e) =>
                e.type === "tool" &&
                e.name === event.name &&
                e.server === event.server &&
                e.status !== "running",
            )
        )
          return null;
        return (
          // biome-ignore lint/suspicious/noArrayIndexKey: MCP events are append-only and may repeat.
          <div className="activity" key={event.name + event.server + i}>
            {event.status === "running" && streaming ? (
              <LoaderCircle className="spin" />
            ) : (
              <Wrench />
            )}
            <span>
              {event.server} / <b>{event.name}</b>
            </span>{" "}
            {event.status === "running" && !streaming ? "interrupted" : event.status}{" "}
            {event.ms !== undefined && `${event.ms} ms`}
          </div>
        );
      })}
      {streaming ? (
        plain
      ) : (
        <Suspense fallback={plain}>
          <Markdown text={message.text} />
        </Suspense>
      )}
      {!streaming && (
        <div className="row actions">
          {message.text && (
            <>
              <button
                type="button"
                className="icon"
                title="Copy answer"
                aria-label="Copy answer"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(message.text);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1800);
                  } catch {
                    window.alert("Copy unavailable. Select the text and copy manually.");
                  }
                }}
              >
                {copied ? <Check /> : <Copy />}
              </button>
              <button
                type="button"
                title="Download Markdown"
                aria-label="Download Markdown"
                className="icon"
                onClick={() => download("relay.md", message.text)}
              >
                <Download />
              </button>
            </>
          )}
          {message.events.map((e) =>
            metrics && e.type === "done" ? (
              <details key="metrics">
                <summary>{(e.ms / 1000).toFixed(2)}s</summary>
                <small>
                  {e.input} tokens in, {e.output} out.{" "}
                  {e.cost > 0
                    ? `Estimated cost $${e.cost.toFixed(6)}. `
                    : e.input + e.output > 0
                      ? "No cost estimate. "
                      : ""}
                  {e.ttft != null && `First token in ${e.ttft} ms.`}
                </small>
              </details>
            ) : null,
          )}
        </div>
      )}
    </article>
  );
});

function deviceOptions(state: Workspace) {
  const key = `relay:${state.user}:`;
  const startup = localStorage.getItem(`${key}startup`);
  const saved = state.profiles.find((p) => `${p.id}@${p.revision}` === startup);
  return {
    startup: saved ? String(saved.id) : "local",
    textSize: localStorage.getItem(`${key}textSize`) || "standard",
    width: localStorage.getItem(`${key}width`) || "standard",
    starters: localStorage.getItem(`${key}starters`) !== "false",
    compact: localStorage.getItem(`${key}compact`) === "true",
    enter: localStorage.getItem(`${key}enter`) !== "false",
    metrics: localStorage.getItem(`${key}metrics`) !== "false",
    confirm: localStorage.getItem(`${key}confirm`) === "true",
    tools: localStorage.getItem(`${key}tools`) !== "false",
  };
}

export default function Chat({
  state,
  refresh,
  theme,
  dark,
  setDark,
}: {
  state: Workspace;
  refresh: () => Promise<void>;
  theme: ReactNode;
  dark: boolean;
  setDark: (value: boolean) => void;
}) {
  const [page, setPage] = useState<Page>();
  const [setup, setSetup] = useState<ModelSetup>();
  const [search, setSearch] = useState("");
  const [collapsed, collapse] = useState(() => deviceOptions(state).compact);
  const [mobile, showMobile] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [chat, setChat] = useState<number>();
  const [options, setOptions] = useState(() => deviceOptions(state));
  function setOption(name: keyof typeof options, value: boolean | string) {
    const saved = name === "startup" && state.profiles.find((p) => String(p.id) === value);
    localStorage.setItem(
      `relay:${state.user}:${name}`,
      saved ? `${saved.id}@${saved.revision}` : String(value),
    );
    setOptions(deviceOptions(state));
  }
  const [profile, setProfile] = useState(options.startup);
  const [effort, setEffort] = useState(
    () => state.profiles.find((p) => String(p.id) === profile)?.effort || "default",
  );
  const [draft, setDraft] = useState("");
  const [file, setFile] = useState<File>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [approval, setApproval] = useState<Approval>();
  const [pending, setPending] = useState(false);
  const [runId, setRunId] = useState("");
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const feed = useRef<HTMLDivElement>(null);
  const keepBottom = useRef(true);
  const nav = useRef<HTMLElement>(null);
  const choices = state.profiles;
  const selected = choices.find((p) => String(p.id) === profile);
  const helium = selected?.provider === "gemini" && selected.model === "gemini-helium";
  const model = selected ? profile : profile === "auto" && state.profiles.length ? "auto" : "local";
  const local = model === "local";
  const enabled = state.servers.filter((s) => s.enabled).length;
  const locked = busy || loading;
  const history = state.chats.filter((c) =>
    c.title.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const open = (p: Page, provider?: ModelSetup) => {
    setSetup(provider);
    setPage(p);
    showMobile(false);
    setSearch("");
  };

  useEffect(() => {
    if (state.desktop) input.current?.focus();
  }, [state.desktop]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") showMobile(false);
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        setPage("Search chats");
        showMobile(false);
        setSearch("");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (mobile) nav.current?.querySelector("button")?.focus();
    if (!mobile) return;
    const breakpoint = window.matchMedia("(max-width: 740px)");
    const close = () => showMobile(false);
    breakpoint.addEventListener("change", close);
    return () => breakpoint.removeEventListener("change", close);
  }, [mobile]);
  useEffect(() => {
    const target = feed.current;
    if (!target) return;
    const obs = new ResizeObserver(() => {
      if (keepBottom.current) target.scrollTop = target.scrollHeight;
    });
    if (target.firstElementChild) obs.observe(target.firstElementChild);
    return () => obs.disconnect();
  }, []);
  useEffect(() => () => controller.current?.abort(), []);
  async function go(id?: number) {
    if (locked) return;
    if ((draft || file) && !confirm("Discard the unsent message?")) return;
    setPage(undefined);
    showMobile(false);
    setError("");
    setLoading(true);
    try {
      const data = id ? await api<{ messages: Message[] }>(`chat/${id}`) : { messages: [] };
      keepBottom.current = true;
      setMessages(data.messages);
      setChat(id);
      setDraft("");
      setFile(undefined);
      requestAnimationFrame(() => input.current?.focus());
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }
  async function removeChat(id: number) {
    if (!confirm("Delete this conversation and its history?")) return;
    try {
      await api("delete", { kind: "chat", id });
      if (chat === id) {
        setChat(undefined);
        setMessages([]);
      }
      await refresh();
    } catch (e) {
      setError(errorText(e));
    }
  }
  async function send() {
    if (locked || controller.current || (!draft.trim() && !file)) return;
    if (
      selected &&
      options.confirm &&
      !confirm(
        "Send this chat, attached file, relevant memory and tool results to " +
          `${selected.provider} (${selected.model})` +
          " for this request?",
      )
    )
      return;
    const text = draft.trim() || "Analyze this file";
    const body = new FormData();
    body.set("text", text);
    body.set("chat", chat ? String(chat) : "");
    body.set("profile", model);
    if (selected) body.set("revision", selected.revision);
    body.set("effort", effort);
    if (!local && !options.tools) body.set("tools", "off");
    if (file) body.set("file", file);
    if (!local) body.set("share", "yes");
    keepBottom.current = true;
    setError("");
    setBusy(true);
    setStatus("Starting…");
    const abort = new AbortController();
    controller.current = abort;
    const history: Message[] = [...messages, { role: "user", text, file: file?.name, events: [] }];
    const response: Message = { role: "assistant", text: "", events: [] };
    const update = () => setMessages([...history, { ...response, events: [...response.events] }]);
    let frame = 0;
    let finished = false,
      started = false;
    try {
      for await (const e of run(body, abort.signal)) {
        if (e.type === "start") {
          started = true;
          setChat(e.chat);
          setRunId(e.run);
          setDraft("");
          setFile(undefined);
          update();
        } else if (e.type === "status") setStatus(e.text);
        else if (e.type === "approval") {
          setPage(undefined);
          showMobile(false);
          setApproval(e);
        } else if (e.type === "error") {
          finished = true;
          if (
            !input.current?.value &&
            !response.text &&
            !response.events.length &&
            /HTTP (429|50[0234])|provider timed out|Task timed out/.test(e.text)
          ) {
            // Preserve any new text the user typed while waiting. Never resend automatically.
            setDraft((current) => current || draft);
            if (file) setFile(file);
          }
          response.text += (response.text ? "\n\n" : "") + e.text;
          setError(e.text);
        } else if (e.type === "delta") {
          response.text += e.text;
          setStatus("Responding…");
          if (!frame)
            frame = requestAnimationFrame(() => {
              frame = 0;
              update();
            });
        } else if (e.type === "done" || e.type === "tool") {
          response.events.push(e);
          if (e.type === "done") finished = true;
          update();
        }
      }
      if (!finished) throw Error("Connection interrupted. Check the conversation before retrying.");
    } catch (e) {
      setError(abort.signal.aborted ? "Stopped." : errorText(e));
    } finally {
      cancelAnimationFrame(frame);
      if (started) update();
      controller.current = null;
      setBusy(false);
      setStatus("");
      setRunId("");
      setApproval(undefined);
      if (started) await refresh().catch((e) => setError(errorText(e)));
    }
  }
  async function stop() {
    const active = controller.current;
    setApproval(undefined);
    active?.abort();
    if (runId)
      await api("stop", { run: runId }).catch(() => {
        if (!controller.current)
          setError("Stream closed. Check chat history to confirm cancellation.");
      });
  }
  async function decide(allow: boolean) {
    if (!approval || pending) return;
    setPending(true);
    try {
      await api("approve", { run: runId, id: approval.id, allow });
      setApproval((current) => (current?.id === approval.id ? undefined : current));
    } catch (e) {
      setError(errorText(e));
      setApproval(undefined);
      await stop();
    } finally {
      setPending(false);
    }
  }
  function chooseFile(f?: File) {
    if (!f) return;
    if (f.size > 2 * 1024 * 1024 || !f.size) {
      setError("Choose a non-empty file up to 2 MB.");
      return;
    }
    setError("");
    setFile(f);
    input.current?.focus();
  }

  const rows = (list: Workspace["chats"]) =>
    list.map((c) => (
      <div className={`history row${chat === c.id ? " current" : ""}`} key={c.id}>
        <button type="button" disabled={locked} title={c.title} onClick={() => go(c.id)}>
          <MessageSquare />
          <span>{c.title}</span>
        </button>
        <button
          type="button"
          className="icon remove"
          aria-label={`Delete ${c.title}`}
          disabled={locked}
          onClick={() => {
            setPage(undefined);
            void removeChat(c.id);
          }}
        >
          <Trash2 />
        </button>
      </div>
    ));
  return (
    <div
      data-size={options.textSize}
      data-width={options.width}
      className={`shell${collapsed ? " collapsed" : ""}${mobile ? " expanded" : ""}`}
    >
      {mobile && (
        <button
          type="button"
          className="scrim"
          aria-label="Close navigation"
          onClick={() => showMobile(false)}
        />
      )}
      <aside ref={nav}>
        <div className="row between side-top">
          <Brand />
          <button
            type="button"
            className="icon"
            aria-label="Collapse sidebar"
            onClick={() => {
              if (mobile) showMobile(false);
              else collapse(true);
            }}
          >
            <PanelLeft />
          </button>
        </div>
        <nav className="navigation">
          <button type="button" className="new" disabled={locked} onClick={() => go()}>
            <Plus />
            New chat
          </button>
          <button type="button" onClick={() => open("Search chats")}>
            <Search />
            Search chats <kbd>Ctrl K</kbd>
          </button>
          <button type="button" disabled={locked} onClick={() => open("MCP servers")}>
            <Cable />
            MCP servers
          </button>
          <button type="button" disabled={locked} onClick={() => open("Memory")}>
            <Brain />
            Memory
          </button>
        </nav>
        <div className="recents">
          <h2>Recent chats</h2>
          {rows(state.chats)}
          {!state.chats.length && <p>Your conversations will appear here.</p>}
        </div>
        <div className="side-end">
          <button type="button" disabled={locked} onClick={() => open("Settings")}>
            <Settings2 />
            Settings
          </button>
          <div className="row person">
            <span className="avatar">{state.user[0].toUpperCase()}</span>
            <b>{state.user}</b>
            <button
              type="button"
              className="icon"
              aria-label="Sign out"
              title="Sign out"
              disabled={locked}
              onClick={() =>
                api("logout", {})
                  .then(refresh)
                  .catch((e) => setError(errorText(e)))
              }
            >
              <LogOut />
            </button>
          </div>
        </div>
      </aside>
      <main inert={mobile} className={messages.length ? "session" : "home"}>
        <header className="row">
          <button
            type="button"
            className="icon mobile-toggle"
            aria-label="Open navigation"
            onClick={() => showMobile(true)}
          >
            <Menu />
          </button>
          {collapsed && (
            <button
              type="button"
              className="icon expand"
              aria-label="Expand sidebar"
              onClick={() => collapse(false)}
            >
              <PanelLeft />
            </button>
          )}
          <label className="picker model">
            <Layers />
            <select
              aria-label="Model"
              value={model}
              disabled={locked}
              onChange={async (e) => {
                const value = e.target.value;
                if (value === "browse" && selected) {
                  setLoading(true);
                  setError("");
                  setStatus("Loading available models…");
                  try {
                    open("Settings", await browseModels(selected));
                  } catch (e) {
                    setError(errorText(e));
                  } finally {
                    setStatus("");
                    setLoading(false);
                  }
                  return;
                }
                if (value === "add") {
                  open("Settings");
                  return;
                }
                setProfile(value);
                setEffort(choices.find((p) => String(p.id) === value)?.effort || "default");
              }}
            >
              <option value="local">Tools only</option>
              {state.profiles.length > 0 && <option value="auto">Auto route</option>}
              {choices.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
              {selected?.has_key && <option value="browse">Browse models with this key…</option>}
              <option value="add">Add model…</option>
            </select>
            <ChevronDown />
          </label>
          <button
            className="connected"
            type="button"
            aria-label={`${enabled} MCP servers enabled`}
            disabled={locked}
            onClick={() => open("MCP servers")}
          >
            {enabled ? <i /> : <Unplug />}
            {enabled} server{enabled === 1 ? "" : "s"} enabled
          </button>
          {theme}
        </header>
        <div
          ref={feed}
          className="feed"
          onScroll={(e) => {
            const t = e.currentTarget;
            keepBottom.current = t.scrollHeight - t.scrollTop - t.clientHeight < 100;
          }}
        >
          <div className="content">
            {messages.map((m, i) => (
              <Response
                message={m}
                metrics={options.metrics}
                streaming={busy && i === messages.length - 1}
                // biome-ignore lint/suspicious/noArrayIndexKey: Positions never change within a chat.
                key={String(chat) + m.role + i}
              />
            ))}
          </div>
        </div>
        <div className="bottom">
          <div className="content">
            {!messages.length && (
              <div className="welcome">
                <Landscape />
                {!state.profiles.length ? (
                  <>
                    <h1>Connect your own model</h1>
                    <div className="setup-choices">
                      <button
                        type="button"
                        className="primary"
                        onClick={() => open("Settings", "openai")}
                      >
                        <KeyRound /> Use an API key
                      </button>
                      <button
                        type="button"
                        className="outline"
                        onClick={() => open("Settings", "ollama")}
                      >
                        <Download /> Use a local model
                      </button>
                    </div>
                    <small>
                      Use your own local model or API key for chat and tasks. Built-in tools work on
                      their own.
                    </small>
                  </>
                ) : (
                  <h1>What can I help with?</h1>
                )}
              </div>
            )}
            {error && (
              <div role="alert">
                {error}
                <button
                  type="button"
                  className="icon"
                  aria-label="Dismiss"
                  onClick={() => setError("")}
                >
                  <X />
                </button>
              </div>
            )}
            {locked && (
              <div className="status" role="status">
                <LoaderCircle className="spin" />
                {status || "Opening chat…"}
              </div>
            )}
            {selected && (
              <small className="destination">
                Your {selected.provider.endsWith("ollama") ? "local model" : "selected provider"}{" "}
                receives your prompt and chat history
                {file && ", file excerpts"}
                {state.preferences.memory && ", relevant memories"}
                {options.tools && selected.tools && " and tool results"}.
              </small>
            )}
            {model === "auto" && (
              <small className="destination">
                You’ll review the chosen provider before sending.
              </small>
            )}
            {!local && !options.tools && (
              <small className="destination">Model tools are off in Settings.</small>
            )}
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                void send();
              }}
            >
              {file && (
                <div className="file row">
                  <FileText />
                  {file.name}
                  <button
                    type="button"
                    className="icon"
                    aria-label="Remove file"
                    onClick={() => setFile(undefined)}
                  >
                    <X />
                  </button>
                </div>
              )}
              <textarea
                ref={input}
                rows={2}
                disabled={loading || (busy && !runId)}
                maxLength={16000}
                aria-label="Message"
                placeholder={
                  local ? "Ask Relay to use a tool or analyze a file…" : "Message Relay…"
                }
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing &&
                    (options.enter || e.ctrlKey || e.metaKey)
                  ) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              <div className="row controls">
                <input
                  hidden
                  ref={fileInput}
                  type="file"
                  aria-label="Upload file"
                  accept=".txt,.md,.csv,.json,.py,.js,.ts,.pdf"
                  onChange={(e) => {
                    chooseFile(e.target.files?.[0]);
                    e.target.value = "";
                  }}
                />
                <button
                  type="button"
                  className="icon attach"
                  title="Attach a file up to 2 MB"
                  aria-label="Attach file"
                  disabled={locked}
                  onClick={() => fileInput.current?.click()}
                >
                  <Paperclip />
                </button>
                {local ? (
                  <button
                    type="button"
                    className="connect"
                    disabled={locked}
                    onClick={() => open("Settings")}
                  >
                    <CirclePlus />
                    {state.profiles.length ? "Manage models" : "Connect model"}
                  </button>
                ) : (
                  <label className="picker effort">
                    <Workflow />
                    <select
                      aria-label="Reasoning effort"
                      disabled={
                        locked ||
                        selected?.provider.endsWith("ollama") ||
                        selected?.provider === "compatible"
                      }
                      value={effort}
                      onChange={(e) => setEffort(e.target.value)}
                    >
                      {efforts.map((e) => (
                        <option key={e} value={e}>
                          {e === "default"
                            ? helium && selected.temperature === null
                              ? "Minimal effort"
                              : "Default effort"
                            : `${e} effort`}
                        </option>
                      ))}
                    </select>
                    <ChevronDown />
                  </label>
                )}
                {busy ? (
                  <button
                    type="button"
                    className="send"
                    aria-label="Stop generation"
                    onClick={stop}
                  >
                    <Square fill="currentColor" />
                  </button>
                ) : (
                  <button
                    type="submit"
                    className="send"
                    aria-label="Send message"
                    disabled={loading || (!file && !draft.trim())}
                  >
                    <ArrowUp />
                  </button>
                )}
              </div>
            </form>
            {!messages.length && options.starters && (
              <div className="starters">
                {starters.map(({ label, icon: Icon, text }) => (
                  <button
                    type="button"
                    key={label}
                    disabled={locked}
                    onClick={() => {
                      if (label === "Analyze a file") fileInput.current?.click();
                      else {
                        setDraft(text);
                        input.current?.focus();
                      }
                    }}
                  >
                    <Icon />
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </main>
      {page && (
        <Modal title={page} close={() => setPage(undefined)}>
          {page === "Search chats" ? (
            <>
              <label className="row search">
                <ListFilter />
                <input
                  type="search"
                  placeholder="Search by title"
                  aria-label="Search chats by title"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              {history.length ? rows(history) : <p>No matching conversations.</p>}
            </>
          ) : (
            <Suspense fallback={<p>Loading…</p>}>
              <Manage
                page={page}
                setup={setup}
                state={state}
                refresh={refresh}
                selectProfile={(p) => {
                  setProfile(String(p.id));
                  setEffort(p.effort);
                  setPage(undefined);
                  setError("");
                  input.current?.focus();
                }}
                appearance={
                  <section className="editor preferences">
                    <h3>Appearance</h3>
                    <label className="row between">
                      Dark mode
                      <input
                        type="checkbox"
                        checked={dark}
                        onChange={(e) => setDark(e.target.checked)}
                      />
                    </label>
                    <label className="row between">
                      Chat text size
                      <select
                        value={options.textSize}
                        onChange={(e) => setOption("textSize", e.target.value)}
                      >
                        <option value="small">Small</option>
                        <option value="standard">Standard</option>
                        <option value="large">Large</option>
                      </select>
                    </label>
                    <label className="row between">
                      Conversation width
                      <select
                        value={options.width}
                        onChange={(e) => setOption("width", e.target.value)}
                      >
                        <option value="narrow">Narrow</option>
                        <option value="standard">Standard</option>
                        <option value="wide">Wide</option>
                      </select>
                    </label>
                    <label className="row between">
                      Show prompt shortcuts
                      <input
                        type="checkbox"
                        checked={options.starters}
                        onChange={(e) => setOption("starters", e.target.checked)}
                      />
                    </label>
                    <label className="row between">
                      Start with sidebar collapsed
                      <input
                        type="checkbox"
                        checked={options.compact}
                        onChange={(e) => setOption("compact", e.target.checked)}
                      />
                    </label>
                    <div className="text-preview">Here is how your messages will look.</div>
                  </section>
                }
                settings={
                  <section className="editor preferences">
                    <h3>Chat on this device</h3>
                    <label className="row between">
                      Startup model
                      <select
                        value={deviceOptions(state).startup}
                        onChange={(e) => setOption("startup", e.target.value)}
                      >
                        <option value="local">Tools only</option>
                        {choices.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    {(
                      [
                        [
                          "enter",
                          "Send with Enter",
                          options.enter
                            ? "Shift+Enter adds a new line."
                            : "Use Ctrl+Enter or ⌘+Enter to send.",
                        ],
                        [
                          "metrics",
                          "Show response details",
                          "Time, token counts and estimated cost.",
                        ],
                        [
                          "tools",
                          "Let models use tools",
                          "Turn off to skip MCP discovery for faster text chat.",
                        ],
                        [
                          "confirm",
                          "Confirm each send to a saved model",
                          "Auto routing, fallback and external tools still ask for approval.",
                        ],
                      ] as const
                    ).map(([name, title, hint]) => (
                      <label key={name} className="row between">
                        <span className="name">
                          {title}
                          <small>{hint}</small>
                        </span>
                        <input
                          type="checkbox"
                          checked={options[name]}
                          onChange={(e) => setOption(name, e.target.checked)}
                        />
                      </label>
                    ))}
                  </section>
                }
                compose={(command) => {
                  if ((draft || file) && !confirm("Replace the unsent message with a tool call?"))
                    return;
                  setPage(undefined);
                  setProfile("local");
                  setEffort("default");
                  setDraft(command);
                  setFile(undefined);
                  requestAnimationFrame(() => input.current?.focus());
                }}
              />
            </Suspense>
          )}
        </Modal>
      )}
      {approval && (
        <Modal title="Approval required" close={() => void decide(false)}>
          <h3>
            {approval.server} / {approval.name}
          </h3>
          <p>
            Review the exact request. Only approve if you trust the destination and intend this
            action.
          </p>
          <pre>{JSON.stringify(approval.arguments, null, 2)}</pre>
          <div className="row">
            <button
              type="button"
              className="outline"
              disabled={pending}
              onClick={() => decide(false)}
            >
              Deny
            </button>
            <button
              type="button"
              disabled={pending}
              className="primary"
              onClick={() => decide(true)}
            >
              Approve once
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
