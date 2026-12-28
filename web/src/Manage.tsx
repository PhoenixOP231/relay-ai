import {
  BookOpen,
  Brain,
  ChevronLeft,
  Download,
  FileUp,
  HardDrive,
  KeyRound,
  LoaderCircle,
  MessagesSquare,
  Palette,
  Pencil,
  PlugZap,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import {
  api,
  browseModels,
  download,
  efforts,
  errorText,
  importGGUF,
  keySource,
  type ModelList,
  type ModelSetup,
  type Profile,
  pullModel,
  type Server,
  type Workspace,
} from "./api";

const providers = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  gemini: "Google Gemini",
  openrouter: "OpenRouter",
  ollama: "Ollama",
  system_ollama: "Ollama on this PC (port 11434)",
  compatible: "OpenAI compatible",
};
const transports = { builtin: "Built-in", stdio: "Standard I/O", http: "Streamable HTTP" };
type Discovery = {
  tools: { name: string; description: string; inputSchema: object }[];
  resources: unknown[];
  prompts: unknown[];
};
function profileName(provider: Profile["provider"], model: string, profiles: Profile[]) {
  const base = `${providers[provider]} ${model.replace(/[^\w .@()+-]/g, " ")}`
    .trim()
    .slice(0, 54)
    .trim();
  let name = base;
  for (let n = 2; profiles.some((profile) => profile.name === name); n++) name = `${base} ${n}`;
  return name;
}
type Entry =
  | { kind: "server"; data?: Partial<Server> }
  | {
      kind: "profile";
      data?: Profile;
      provider?: Profile["provider"];
      source?: Profile;
      catalog?: ModelList;
    }
  | { kind: "memory"; data?: Workspace["memories"][number] };
function portable({ name, transport, target, timeout, retries, blocked }: Server) {
  return { name, transport, target, timeout, retries, blocked, enabled: false };
}
function importServer(raw: string) {
  const s = JSON.parse(raw);
  if (
    !s ||
    typeof s.name !== "string" ||
    !Object.hasOwn(transports, s.transport) ||
    typeof s.target !== "string" ||
    !Number.isInteger(s.timeout) ||
    !Number.isInteger(s.retries) ||
    !Array.isArray(s.blocked) ||
    s.blocked.some((v: unknown) => typeof v !== "string")
  )
    throw Error("Select a Relay server configuration file.");
  return portable(s);
}
function num(
  label: string,
  name: string,
  value: number | null,
  min = 0,
  max?: number,
  step: number | "any" = 1,
) {
  return (
    <label>
      {label}
      <input
        name={name}
        type="number"
        step={step}
        required={name !== "temperature"}
        min={min}
        max={max}
        defaultValue={value ?? ""}
      />
    </label>
  );
}
type Source = "Installed" | "Download" | "Import GGUF";

function LocalModel({
  source,
  ready,
}: {
  source: Source;
  ready: (name: string, tools: boolean) => void;
}) {
  const [id, choose] = useState("");
  const [status, report] = useState("");
  const [error, fail] = useState("");
  const active = useRef<AbortController | null>(null);
  const browse = useRef<HTMLInputElement>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function start(file?: File) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    fail("");
    report(file ? "Reading file…" : "Starting download…");
    try {
      if (file) {
        const result = await importGGUF(file, controller.signal, report);
        if (!controller.signal.aborted) ready(result.model, result.tools);
        return;
      }
      const name = id.trim();
      for await (const event of pullModel(name, controller.signal)) {
        if (event.error) throw Error(event.error);
        if (event.status === "ready") {
          report("Checking model support…");
          const catalog = await api<ModelList>("models", { provider: "ollama" });
          const saved = catalog.models.find(
            (m) =>
              m.toLowerCase() === name.toLowerCase() ||
              m.toLowerCase() === `${name.toLowerCase()}:latest`,
          );
          if (!saved) throw Error("No chat model found. Choose a local text generation model.");
          if (!controller.signal.aborted) ready(saved, catalog.tools?.[saved] ?? false);
          return;
        }
        report(event.status);
      }
      throw Error("The transfer stopped before completion.");
    } catch (e) {
      if (!controller.signal.aborted) fail(errorText(e));
    } finally {
      active.current = null;
      report("");
    }
  }
  return (
    <div className="editor transfer">
      {source === "Import GGUF" ? (
        <>
          <input
            ref={browse}
            hidden
            type="file"
            aria-label="GGUF file"
            accept=".gguf"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void start(file);
            }}
          />
          <button
            type="button"
            className="file-zone"
            disabled={!!status}
            onClick={() => browse.current?.click()}
          >
            <FileUp />
            <b>Choose a GGUF file</b>
            <small>Open Downloads and select a single .gguf chat model</small>
          </button>
          <small>
            Relay keeps your original file. Allow twice its size in free space during import. Only
            open models from sources you trust.
          </small>
        </>
      ) : (
        <>
          <label>
            Ollama model name
            <input
              value={id}
              disabled={!!status}
              maxLength={150}
              placeholder="e.g. llama3.2:3b"
              onChange={(e) => choose(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  if (id.trim()) void start();
                }
              }}
            />
          </label>
          <small>
            Paste a model name or publisher/model:tag from the{" "}
            <a href="https://ollama.com/library" target="_blank" rel="noreferrer">
              Ollama library
            </a>
            . Check the size and license first.
          </small>
          {!status && (
            <button
              type="button"
              className="primary"
              disabled={!id.trim()}
              onClick={() => void start()}
            >
              <Download /> Download model
            </button>
          )}
        </>
      )}
      {status && (
        <div className="row between">
          <small role="status">{status}</small>
          <button type="button" className="outline" onClick={() => active.current?.abort()}>
            Cancel
          </button>
        </div>
      )}
      {error && <div role="alert">{error}</div>}
    </div>
  );
}
function Editor({
  entry,
  manageLocal,
  profiles,
  perform,
  clearError,
  save,
  back,
}: {
  entry: Entry;
  manageLocal?: boolean;
  profiles: Profile[];
  perform: (action: () => Promise<void>) => Promise<void>;
  clearError: () => void;
  save: (data: object) => void;
  back: () => void;
}) {
  const [transport, setTransport] = useState(
    entry.kind === "server" ? entry.data?.transport || "http" : "http",
  );
  const [provider, setProvider] = useState(
    entry.kind === "profile" ? entry.data?.provider || entry.provider || "openai" : "openai",
  );
  const [effort, setEffort] = useState(
    entry.kind === "profile" ? entry.data?.effort || "default" : "default",
  );
  const id = entry.data?.id;
  const savedKey = entry.kind === "profile" ? entry.source : undefined;
  const initial = entry.kind === "profile" ? entry.catalog : undefined;
  const [catalog, setCatalog] = useState<ModelList | undefined>(initial);
  const [manual, setManual] = useState(false);
  const [model, setModel] = useState(entry.kind === "profile" ? entry.data?.model || "" : "");
  const [name, setName] = useState(entry.kind === "profile" ? entry.data?.name : undefined);
  const discoverable = entry.kind === "profile" && !id && provider !== "compatible";
  const connect = discoverable && !manual && !catalog;
  const [source, setSource] = useState<Source>("Installed");
  const isLocal = provider === "ollama" || provider === "system_ollama";
  const transfer = manageLocal && provider === "ollama" && connect && source !== "Installed";
  function resetModels() {
    clearError();
    setEffort("default");
    setModel("");
    setCatalog(undefined);
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (transfer) return;
    const form = e.currentTarget;
    const d = Object.fromEntries(new FormData(form));
    const key = String(d.key || "").trim() || undefined;
    if (connect) {
      void perform(async () => {
        const result = await api<ModelList>(
          "models",
          savedKey ? { key_source: keySource(savedKey) } : { provider, key },
        );
        if (!result.models.length) {
          throw Error(
            provider === "ollama"
              ? "No local models found. Download a model first."
              : "No models found. Check your provider access or enter a model manually.",
          );
        }
        setCatalog(result);
        setModel(
          result.models.includes(result.recommended) ? result.recommended : result.models[0],
        );
        requestAnimationFrame(() =>
          form.querySelector<HTMLSelectElement>("select[name=model]")?.focus(),
        );
      });
      return;
    }
    const base = { id, name: d.name };
    if (entry.kind === "memory") save({ id, text: d.text });
    else if (entry.kind === "server")
      save({
        ...base,
        transport,
        target: d.target || "",
        token: d.token || undefined,
        timeout: Number(d.timeout),
        retries: Number(d.retries),
        enabled: !!d.enabled,
        blocked: String(d.blocked)
          .split(/[\s,]+/)
          .filter(Boolean),
      });
    else
      save({
        id,
        name: String(d.name || "").trim() || profileName(provider, model, profiles),
        provider,
        model,
        key,
        key_source: savedKey ? keySource(savedKey) : undefined,
        effort,
        temperature: d.temperature ? Number(d.temperature) : null,
        context: Number(d.context),
        budget: Number(d.budget),
        max_cost: Number(d.max_cost),
        input_price: Number(d.input_price),
        output_price: Number(d.output_price),
        tools: !!d.tools,
        fallback: Number(d.fallback) || null,
      });
  }
  return (
    <form className="editor" onSubmit={submit}>
      <button className="back" type="button" onClick={back}>
        <ChevronLeft />
        Back
      </button>
      <h3>
        {id ? "Edit" : "Add"} {entry.kind === "profile" ? "model" : entry.kind}
      </h3>
      {entry.kind === "memory" ? (
        <>
          <label>
            Memory
            <textarea
              name="text"
              required
              rows={4}
              maxLength={2000}
              defaultValue={entry.data?.text}
              placeholder="I prefer concise summaries."
            />
          </label>
          <small>Keep passwords, credentials and personal details out of memory.</small>
        </>
      ) : (
        entry.kind === "server" && (
          <label>
            Name
            <input required name="name" maxLength={60} defaultValue={entry.data?.name} />
          </label>
        )
      )}
      {entry.kind === "server" && (
        <>
          <label>
            Transport
            <select
              value={transport}
              disabled={!!entry.data?.has_token}
              onChange={(e) => setTransport(e.target.value as Server["transport"])}
            >
              {Object.entries(transports).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          {transport !== "builtin" && (
            <label>
              {transport === "http"
                ? "Approved HTTPS endpoint"
                : "Operator preset name (staff only)"}
              <input
                key={transport}
                required
                readOnly={!!entry.data?.has_token}
                name="target"
                type={transport === "http" ? "url" : "text"}
                defaultValue={entry.data?.transport === transport ? entry.data?.target : ""}
              />
            </label>
          )}
          {transport === "stdio" && (
            <small>
              Only staff can configure standard I/O presets. Enter the preset name, never a command.
            </small>
          )}
          {transport === "http" && (
            <small>Exports include the endpoint. Keep credentials in the token field.</small>
          )}
          {transport === "http" && (
            <label>
              Bearer token
              <input
                type="password"
                name="token"
                maxLength={4096}
                autoComplete="new-password"
                placeholder={entry.data?.has_token ? "Stored. Leave blank to keep." : "Optional"}
              />
            </label>
          )}
          {entry.data?.has_token && (
            <small>To change a credentialed destination, add a new server.</small>
          )}
          <div className="pair">
            {num("Timeout (seconds)", "timeout", entry.data?.timeout ?? 15, 1, 60)}
            {num("Safe retries", "retries", entry.data?.retries ?? 1, 0, 2)}
          </div>
          <label>
            Blocked tool names
            <input
              name="blocked"
              placeholder="Separate names with commas"
              defaultValue={entry.data?.blocked?.join(", ")}
            />
          </label>
          <label className="check">
            <input type="checkbox" name="enabled" defaultChecked={entry.data?.enabled ?? true} />
            Enable server
          </label>
          {entry.data && !id && (
            <small>
              Check the imported destination before enabling. Credentials are never imported.
            </small>
          )}
        </>
      )}
      {entry.kind === "profile" && (
        <>
          <label>
            Provider
            <select
              name="provider"
              disabled={!!entry.data?.has_key || !!savedKey}
              value={provider}
              onChange={(e) => {
                setSource("Installed");
                setProvider(e.target.value as Profile["provider"]);
                setManual(false);
                resetModels();
              }}
            >
              {Object.entries(providers)
                .filter(([v]) => v !== "system_ollama" || manageLocal || provider === v)
                .map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
            </select>
          </label>
          {provider === "ollama" && manageLocal && connect && (
            <>
              <div className="source-switch">
                {(["Installed", "Download", "Import GGUF"] as const).map((s) => (
                  <button
                    type="button"
                    key={s}
                    aria-pressed={s === source}
                    onClick={() => {
                      clearError();
                      setSource(s);
                    }}
                  >
                    {s}
                  </button>
                ))}
              </div>
              {transfer && (
                <LocalModel
                  key={source}
                  source={source}
                  ready={(id, tools) => {
                    clearError();
                    setCatalog({ models: [id], recommended: id, tools: { [id]: tools } });
                    setModel(id);
                  }}
                />
              )}
            </>
          )}
          {savedKey && (
            <small>
              Using the saved key from <b>{savedKey.name}</b>. Saving adds a separate profile. Check
              pricing and limits for the new model.
            </small>
          )}
          {!isLocal && !savedKey && (
            <label>
              API key
              <input
                type="password"
                name="key"
                key={provider}
                maxLength={4096}
                autoComplete="off"
                spellCheck={false}
                onChange={() => {
                  if (catalog) resetModels();
                }}
                required={!entry.data?.has_key && provider !== "compatible"}
                placeholder={entry.data?.has_key ? "Stored. Leave blank to keep." : ""}
              />
            </label>
          )}
          {transfer ? null : connect ? (
            <small>
              {isLocal
                ? "Choose Connect to list models already installed in Ollama."
                : savedKey
                  ? "Connect to refresh the available models for this key."
                  : `Connect sends this key to ${providers[provider]} to list available models. Relay stores it only after you save.`}
            </small>
          ) : (
            <>
              <label htmlFor="model-id">
                {catalog ? `Available models (${catalog.models.length})` : "Model ID"}
                {catalog ? (
                  <select
                    id="model-id"
                    name="model"
                    required
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  >
                    {savedKey && (
                      <option disabled value="">
                        Choose a model…
                      </option>
                    )}
                    {catalog.models.map((id) => (
                      <option key={id} value={id}>
                        {id}
                        {id === savedKey?.model ? " (current)" : ""}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    id="model-id"
                    name="model"
                    required
                    maxLength={150}
                    placeholder="Provider model ID"
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  />
                )}
              </label>
              <label>
                Name
                <input
                  name="name"
                  required={!!id}
                  maxLength={60}
                  value={name ?? (model ? profileName(provider, model, profiles) : "")}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              {catalog?.tools?.[model] === false && (
                <small>This model supports text chat. Tool calls are off for this profile.</small>
              )}
              <details>
                <summary>Advanced settings</summary>
                <div className="editor">
                  <label className="check">
                    <input
                      type="checkbox"
                      name="tools"
                      key={model}
                      defaultChecked={entry.data?.tools ?? catalog?.tools?.[model] ?? true}
                    />
                    Model supports tool calls
                  </label>
                  <div className="pair">
                    <label>
                      Reasoning effort
                      <select
                        value={effort}
                        disabled={isLocal || provider === "compatible"}
                        onChange={(e) => setEffort(e.target.value)}
                      >
                        {efforts.map((v) => (
                          <option key={v} value={v}>
                            {v === "default" && provider === "gemini" && model === "gemini-helium"
                              ? "default (minimal without temperature)"
                              : v}
                          </option>
                        ))}
                      </select>
                    </label>
                    {effort === "default" &&
                      provider !== "anthropic" &&
                      num(
                        "Temperature (optional)",
                        "temperature",
                        entry.data?.temperature ?? null,
                        0,
                        1,
                        "any",
                      )}
                    {num("Context limit", "context", entry.data?.context ?? 8192, 1024, 2000000)}
                    {num("Token budget", "budget", entry.data?.budget ?? 4096, 512, 2000000)}
                  </div>
                  <small>
                    Enter USD per million tokens. Zero disables estimates or the spending limit.
                  </small>
                  <div className="pair">
                    {num(
                      "Input price",
                      "input_price",
                      entry.data?.input_price ?? 0,
                      0,
                      undefined,
                      "any",
                    )}
                    {num(
                      "Output price",
                      "output_price",
                      entry.data?.output_price ?? 0,
                      0,
                      undefined,
                      "any",
                    )}
                    {num(
                      "Maximum cost (USD)",
                      "max_cost",
                      entry.data?.max_cost ?? 0,
                      0,
                      undefined,
                      "any",
                    )}
                    <label>
                      Fallback model
                      <select name="fallback" defaultValue={entry.data?.fallback || ""}>
                        <option value="">None</option>
                        {profiles
                          .filter((p) => p.id !== id)
                          .map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name}
                            </option>
                          ))}
                      </select>
                    </label>
                  </div>
                </div>
              </details>
            </>
          )}
        </>
      )}
      {!transfer && (
        <button type="submit" className="primary">
          {connect ? "Connect" : `Save ${entry.kind === "profile" ? "model" : entry.kind}`}
        </button>
      )}
      {!transfer && discoverable && (
        <button
          type="button"
          className="link"
          onClick={() => {
            setManual(!manual);
            resetModels();
          }}
        >
          {manual ? "Find available models" : "Enter model manually"}
        </button>
      )}
    </form>
  );
}

function Item({
  title,
  info,
  children,
  edit,
  use,
  remove,
}: {
  title: string;
  info: string;
  children?: ReactNode;
  edit: () => void;
  use?: () => void;
  remove: () => void;
}) {
  return (
    <section className="item">
      <div className="row">
        <div className="name">
          <b>{title}</b>
          <small>{info}</small>
        </div>
        {use && (
          <button type="button" className="outline" onClick={use}>
            Use now
          </button>
        )}
        <button
          className="icon"
          type="button"
          aria-label={`Edit ${title}`}
          title="Edit"
          onClick={edit}
        >
          <Pencil />
        </button>
        <button
          className="icon"
          type="button"
          aria-label={`Delete ${title}`}
          title="Delete"
          onClick={remove}
        >
          <Trash2 />
        </button>
      </div>
      {children}
    </section>
  );
}
export default function Manage({
  page,
  setup,
  state,
  refresh,
  compose,
  settings,
  appearance,
  selectProfile,
}: {
  page: string;
  setup?: ModelSetup;
  state: Workspace;
  refresh: () => Promise<void>;
  compose: (command: string) => void;
  settings: ReactNode;
  appearance: ReactNode;
  selectProfile: (profile: Profile) => void;
}) {
  const [section, sectionTo] = useState("Models");
  const [edit, setEdit] = useState<Entry | undefined>(
    typeof setup === "object"
      ? { kind: "profile", provider: setup.source.provider, ...setup }
      : setup
        ? { kind: "profile", provider: setup }
        : undefined,
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState("");
  const [test, setTest] = useState<{ id: number; catalog: Discovery }>();
  function open(entry?: Entry) {
    setEdit(entry);
    setError("");
    setTest(undefined);
    setInfo("");
  }
  async function perform(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setInfo("");
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function save(kind: string, data: object) {
    void perform(async () => {
      await api(kind, data);
      await refresh();
      open();
      setInfo(
        kind === "delete"
          ? "Deleted."
          : kind === "profile"
            ? "Saved. Choose Use now to start chatting."
            : "Saved.",
      );
    });
  }
  function remove(kind: string, id: number) {
    if (confirm(`Permanently delete this ${kind === "profile" ? "model" : kind}?`))
      save("delete", { kind, id });
  }
  function browse(source: Profile) {
    void perform(async () => {
      open({ kind: "profile", provider: source.provider, ...(await browseModels(source)) });
    });
  }
  function changeServer(s: Server, enabled: boolean, blocked = s.blocked) {
    save("server", { ...portable(s), id: s.id, enabled, blocked });
  }
  return (
    <>
      <fieldset disabled={busy}>
        {edit ? (
          <Editor
            entry={edit}
            manageLocal={state.manage_local}
            profiles={state.profiles}
            perform={perform}
            clearError={() => setError("")}
            save={(data) => save(edit.kind, data)}
            back={() => open()}
          />
        ) : page === "MCP servers" ? (
          <>
            <p>Connect tools, resources and prompts. Review each external call before it runs.</p>
            <div className="row">
              <button type="button" className="primary" onClick={() => open({ kind: "server" })}>
                <Plus />
                Add server
              </button>
              <label className="outline upload">
                <Upload />
                Import
                <input
                  type="file"
                  accept=".json"
                  aria-label="Import configuration"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file)
                      void perform(async () => {
                        if (file.size > 65536) throw Error("Configuration exceeds 64 KB.");
                        open({ kind: "server", data: importServer(await file.text()) });
                      });
                  }}
                />
              </label>
            </div>
            {state.servers.map((s) => (
              <Item
                key={s.id}
                title={s.name}
                info={`${transports[s.transport]} ${s.target}`}
                edit={() => open({ kind: "server", data: s })}
                remove={() => remove("server", s.id)}
              >
                <div className="row tools">
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={s.enabled}
                      onChange={(e) => changeServer(s, e.target.checked)}
                    />
                    Enabled
                  </label>
                  <button
                    type="button"
                    onClick={() =>
                      perform(async () => {
                        setTest(undefined);
                        setTest({
                          id: s.id,
                          catalog: await api<Discovery>("discover", { id: s.id }),
                        });
                      })
                    }
                  >
                    <PlugZap />
                    Test
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      download("relay-server.json", JSON.stringify(portable(s), null, 2))
                    }
                  >
                    <Download />
                    Export
                  </button>
                </div>
                {test?.id === s.id && (
                  <div className="catalog">
                    <b>Connected</b>
                    <p>
                      {(["tools", "resources", "prompts"] as const)
                        .map((kind) => {
                          const count = test.catalog[kind].length;
                          return `${count} ${count === 1 ? kind.slice(0, -1) : kind}`;
                        })
                        .join(", ")}
                    </p>
                    {test.catalog.tools.map((t) => (
                      <details key={t.name}>
                        <summary>
                          {t.name} {s.blocked.includes(t.name) && "(blocked)"}
                        </summary>
                        <p>{t.description}</p>
                        <pre>{JSON.stringify(t.inputSchema, null, 2)}</pre>
                        {s.enabled && !s.blocked.includes(t.name) && (
                          <button
                            type="button"
                            className="primary"
                            onClick={() => {
                              const required =
                                "required" in t.inputSchema && Array.isArray(t.inputSchema.required)
                                  ? t.inputSchema.required.filter((k) => typeof k === "string")
                                  : [];
                              const args = Object.fromEntries(required.map((k) => [k, ""]));
                              compose(`/call ${s.name} ${t.name} ${JSON.stringify(args)}`);
                            }}
                          >
                            Draft tool call
                          </button>
                        )}{" "}
                        <button
                          type="button"
                          className="outline"
                          onClick={() =>
                            changeServer(
                              s,
                              s.enabled,
                              s.blocked.includes(t.name)
                                ? s.blocked.filter((n) => n !== t.name)
                                : [...s.blocked, t.name],
                            )
                          }
                        >
                          {s.blocked.includes(t.name) ? "Unblock" : "Block"} tool
                        </button>
                      </details>
                    ))}
                    {(["resources", "prompts"] as const).map(
                      (k) =>
                        test.catalog[k].length > 0 && (
                          <details key={k}>
                            <summary>{k}</summary>
                            <pre>{JSON.stringify(test.catalog[k], null, 2)}</pre>
                          </details>
                        ),
                    )}
                  </div>
                )}
              </Item>
            ))}
          </>
        ) : page === "Settings" ? (
          <div className="settings-layout">
            <div className="settings-nav">
              {(
                [
                  ["Models", HardDrive],
                  ["Chat", MessagesSquare],
                  ["Appearance", Palette],
                  ["Memory", Brain],
                  ["How to use", BookOpen],
                ] as const
              ).map(([name, Icon]) => (
                <button
                  key={name}
                  type="button"
                  aria-pressed={section === name}
                  onClick={() => {
                    sectionTo(name);
                    open();
                  }}
                >
                  <Icon />
                  {name}
                </button>
              ))}
            </div>
            <section className="settings-pane" key={section}>
              {section === "Models" && (
                <>
                  <h3>Models</h3>
                  <p>Choose where Relay runs your chats. You can switch models at any time.</p>
                  <div className="model-actions">
                    <button
                      type="button"
                      onClick={() => open({ kind: "profile", provider: "ollama" })}
                    >
                      <HardDrive />
                      <span>
                        <b>Local model</b>
                        <small>
                          {state.manage_local
                            ? "Find, download or import a GGUF file"
                            : "Connect to Ollama"}
                        </small>
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => open({ kind: "profile", provider: "openai" })}
                    >
                      <KeyRound />
                      <span>
                        <b>API key</b>
                        <small>Connect your preferred provider</small>
                      </span>
                    </button>
                  </div>
                  <div className="row between saved-title">
                    <h4>Saved models</h4>
                    <button
                      type="button"
                      className="link"
                      onClick={() => open({ kind: "profile" })}
                    >
                      <Plus />
                      Add model
                    </button>
                  </div>
                  {!state.profiles.length && (
                    <p>No saved models yet. Tools only is available immediately.</p>
                  )}
                  {state.profiles.map((p) => (
                    <Item
                      key={p.id}
                      title={p.name}
                      info={`${providers[p.provider]} / ${p.model}`}
                      use={() => selectProfile(p)}
                      edit={() => open({ kind: "profile", data: p })}
                      remove={() => remove("profile", p.id)}
                    >
                      {p.has_key && (
                        <button type="button" className="link" onClick={() => browse(p)}>
                          Browse models with this key
                        </button>
                      )}
                    </Item>
                  ))}
                  <button
                    type="button"
                    className="help-link"
                    onClick={() => sectionTo("How to use")}
                  >
                    <BookOpen />
                    How to add a model
                  </button>
                </>
              )}
              {section === "Chat" && settings}
              {section === "Appearance" && appearance}
              {section === "Memory" && (
                <>
                  <h3>Memory</h3>
                  <p>
                    Control when Relay uses notes from Memory and how long to keep them. Chat
                    history is separate.
                  </p>
                  <MemoryPreferences state={state} save={save} />
                </>
              )}
              {section === "How to use" && <Guide managed={!!state.manage_local} />}
            </section>
          </div>
        ) : (
          <Memory state={state} save={save} open={open} remove={remove} />
        )}
      </fieldset>
      {busy && (
        <p role="status">
          <LoaderCircle className="spin" /> Working…
        </p>
      )}
      {error && <div role="alert">{error}</div>}
      {info && <p role="status">{info}</p>}
    </>
  );
}
function Guide({ managed }: { managed: boolean }) {
  return (
    <section className="guide">
      <h3>How to use Relay</h3>
      <p>
        Connect your own local model or API key to run tasks. Set your preferred startup model under
        Chat.
      </p>
      <div>
        <details open>
          <summary>Add a local model</summary>
          <ol>
            <li>
              Open <b>Settings → Models → Local model</b>.
            </li>
            {managed ? (
              <>
                <li>
                  For a new model, choose <b>Download</b>. Copy a name such as <b>llama3.2:3b</b>{" "}
                  from the{" "}
                  <a href="https://ollama.com/library" target="_blank" rel="noreferrer">
                    Ollama library
                  </a>{" "}
                  and choose <b>Download model</b>.
                </li>
                <li>
                  To reuse a model, choose <b>Installed → Connect</b>. For a separate Ollama
                  installation, change Provider to <b>Ollama on this PC</b> and choose{" "}
                  <b>Connect</b>.
                </li>
              </>
            ) : (
              <li>
                Start Ollama on the Relay host, install a chat model there, then choose{" "}
                <b>Connect</b>.
              </li>
            )}
            <li>
              Choose a model, then <b>Save model → Use now</b>. Models without tool support can
              still answer text questions.
            </li>
          </ol>
        </details>
        <details>
          <summary>Import a model downloaded in your browser</summary>
          <ol>
            <li>
              Download a single, complete <b>.gguf</b> chat model from a trusted publisher. Check
              the license, RAM and storage requirements.
            </li>
            <li>
              Open the Relay desktop app and select{" "}
              <b>Settings → Models → Local model → Import GGUF</b>.
            </li>
            <li>
              Click <b>Choose a GGUF file</b>, open Downloads and select the file. Leave the window
              open until import finishes.
            </li>
            <li>
              Give it a friendly name, then click <b>Save model → Use now</b>. You can use it
              offline.
            </li>
          </ol>
          <p>
            For split files or other formats, import them with a compatible Ollama installation
            first. Removing a Relay profile leaves the model on disk.
          </p>
        </details>
        <details>
          <summary>Try the built-in tools</summary>
          <p>
            Start a new chat, type <b>Calculate (128 + 47) * 12</b> and press the send arrow. The
            answer should be 2100.
          </p>
        </details>
        <details>
          <summary>Connect an API key</summary>
          <p>
            Already connected? Open <b>Models</b> and choose <b>Browse models with this key</b>{" "}
            under a saved model. Each visit refreshes the list. Pick a model and choose{" "}
            <b>Save model → Use now</b>. Switch between saved models in the chat header. Access and
            pricing depend on your account.
          </p>
          <p>
            Choose <b>Models → API key</b>. Pick a provider, paste the key in its key field and
            select <b>Connect</b>. Choose a model and save it. Select it in the chat header to use
            it now, or set <b>Startup model</b> for next time.
          </p>
          <p>
            Hosted models need internet and may charge for requests. Keep keys out of chat. Use
            Advanced settings for token limits, prices and a spending estimate.
          </p>
        </details>
        <details>
          <summary>Get quicker replies</summary>
          <p>
            Use lower reasoning effort for short questions. High effort can take longer. Turn off{" "}
            <b>Let models use tools</b> to skip tool discovery for text chat. Turn it back on for
            calculations and connected services.
          </p>
        </details>
        <details>
          <summary>Attach files and use tools</summary>
          <p>
            Use the paperclip for a text, code, CSV, JSON or PDF file up to 2 MB. Ask a specific
            question. Long files may be shortened to relevant excerpts.
          </p>
          <p>
            <b>Tools only</b> runs utilities without a language model. In <b>MCP servers</b>, test a
            connection to see its tools. Block individual tools or disable the server. Check the
            destination and arguments before approving an external action.
          </p>
        </details>
        <details>
          <summary>Control sharing and memory</summary>
          <p>
            Check the destination above the message box. A provider can receive recent chat, file
            excerpts, relevant memories and tool results. Sending to a selected model skips the OK
            dialog by default. Auto routing, fallback and external tools still ask.
          </p>
          <p>
            Open <b>Memory</b> to add or remove notes. Enable recall and save a retention period
            under Settings / Memory. Deleting a chat leaves saved notes intact. Start a new chat for
            a separate conversation.
          </p>
        </details>
        <details>
          <summary>Send, search and save chats</summary>
          <p>
            Enter sends by default. Shift+Enter adds a line. With <b>Send with Enter</b> off, use
            Ctrl+Enter. Ctrl+K searches chat titles. Use the icons under a reply to copy it or
            download Markdown. Expand the time to see token use and available cost estimates.
          </p>
        </details>
        <details>
          <summary>Fix a slow or failed request</summary>
          <p>
            Use <b>Stop</b> to interrupt a response. Check the chat and any external actions before
            retrying. For HTTP 429, check your quota or wait. For 500, 502, 503 or 504, the provider
            may be busy. Try another model or wait a moment.
          </p>
          <p>
            For key errors, edit the model with the pencil and check the provider and key. If a
            model is missing, confirm that your account can access it.
          </p>
        </details>
      </div>
    </section>
  );
}

function MemoryPreferences({
  state,
  save,
}: {
  state: Workspace;
  save: (k: string, d: object) => void;
}) {
  return (
    <form
      className="editor"
      onSubmit={(e) => {
        e.preventDefault();
        const d = new FormData(e.currentTarget);
        save("preferences", { memory: d.has("memory"), retention: Number(d.get("retention")) });
      }}
    >
      <label className="check">
        <input type="checkbox" name="memory" defaultChecked={state.preferences.memory} />
        Use saved memories in chats
      </label>
      {num("Keep memories for (days)", "retention", state.preferences.retention, 1, 3650)}
      <button type="submit" className="outline">
        Save memory settings
      </button>
    </form>
  );
}
function Memory({
  state,
  save,
  open,
  remove,
}: {
  state: Workspace;
  save: (k: string, d: object) => void;
  open: (e: Entry) => void;
  remove: (k: string, id: number) => void;
}) {
  const [query, setQuery] = useState("");
  const matches = state.memories.filter((m) =>
    m.text.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <MemoryPreferences state={state} save={save} />
      <div className="row between">
        <h3>Saved memories</h3>
        <button type="button" className="primary" onClick={() => open({ kind: "memory" })}>
          <Plus />
          Add memory
        </button>
      </div>
      <input
        type="search"
        placeholder="Search memories"
        aria-label="Search memories"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {matches.map((m) => (
        <Item
          key={m.id}
          title={m.text}
          info={new Date(m.updated).toLocaleDateString()}
          edit={() => open({ kind: "memory", data: m })}
          remove={() => remove("memory", m.id)}
        />
      ))}
      {!matches.length && <p>{query ? "No matching memories." : "No memories saved."}</p>}
    </>
  );
}
