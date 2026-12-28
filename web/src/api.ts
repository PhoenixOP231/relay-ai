export interface Profile {
  revision: string;
  id: number;
  name: string;
  provider:
    | "openai"
    | "anthropic"
    | "gemini"
    | "openrouter"
    | "ollama"
    | "system_ollama"
    | "compatible";
  model: string;
  has_key: boolean;
  effort: string;
  temperature: number | null;
  context: number;
  budget: number;
  max_cost: number;
  input_price: number;
  output_price: number;
  tools: boolean;
  fallback: number | null;
}
export interface Server {
  id: number;
  name: string;
  transport: "builtin" | "stdio" | "http";
  target: string;
  has_token: boolean;
  timeout: number;
  retries: number;
  enabled: boolean;
  blocked: string[];
}
export interface State {
  csrf: string;
  user: string | null;
  registration: boolean;
  first_visit?: boolean;
}
export interface Workspace extends State {
  user: string;
  desktop?: boolean;
  manage_local?: boolean;
  chats: { id: number; title: string; updated: string }[];
  servers: Server[];
  profiles: Profile[];
  memories: { id: number; text: string; updated: string }[];
  preferences: { memory: boolean; retention: number };
}
export interface Approval {
  type: "approval";
  id: string;
  name: string;
  server: string;
  arguments: object;
}
export interface Tool {
  type: "tool";
  name: string;
  server: string;
  status: "running" | "success" | "failed" | "denied";
  ms?: number;
}
export interface Done {
  type: "done";
  ms: number;
  input: number;
  output: number;
  cost: number;
  ttft: number | null;
}
export type RunEvent =
  | Approval
  | Tool
  | Done
  | { type: "start"; chat: number; run: string }
  | { type: "delta" | "error" | "status"; text: string };
export interface Message {
  role: "user" | "assistant";
  text: string;
  events: (Tool | Done)[];
  file?: string;
}
export const efforts = ["default", "low", "medium", "high"];
export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Request failed. Try again.";
}
let csrf = "";
async function request(path: string, body?: object, signal?: AbortSignal) {
  const headers = new Headers();
  if (body) headers.set("X-CSRFToken", csrf);
  const multipart = body instanceof FormData;
  if (body && !multipart) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api/${path}`, {
    method: body ? "POST" : "GET",
    headers,
    body: multipart ? body : JSON.stringify(body),
    signal,
    cache: "no-store",
    redirect: "error",
  });
  if (!response.ok) {
    if (response.status === 401 && path !== "login" && path !== "register")
      window.location.reload();
    const result = await response.json().catch(() => ({}));
    throw Error(result.error || `Request failed (${response.status}). Please try again.`);
  }
  return response;
}
export async function api<T = unknown>(path: string, body?: object): Promise<T> {
  return (await request(path, body)).json();
}
export type ModelList = { models: string[]; recommended: string; tools?: Record<string, boolean> };
export type ModelSetup = "openai" | "ollama" | { source: Profile; catalog: ModelList };
export function keySource({ id, revision }: Profile) {
  return { id, revision };
}
export async function browseModels(source: Profile) {
  const catalog = await api<ModelList>("models", { key_source: keySource(source) });
  if (!catalog.models.length) throw Error("This key returned no compatible chat models.");
  return { source, catalog };
}
export async function fetchState() {
  const state = await api<State | Workspace>("state");
  csrf = state.csrf;
  return state;
}
export async function openWorkspace() {
  const ticket = location.hash.match(/^#launch=([a-f0-9]{64})$/)?.[1];
  if (!ticket) return fetchState();
  history.replaceState(null, "", location.pathname);
  await fetchState();
  await api("desktop", { ticket });
  return fetchState();
}
export function run(body: FormData, signal: AbortSignal) {
  return readStream<RunEvent>("run", body, signal);
}
export function pullModel(model: string, signal: AbortSignal) {
  return readStream<{ status: string; error?: string }>("pull", { model }, signal);
}
export async function importGGUF(
  file: File,
  signal: AbortSignal,
  progress: (value: string) => void,
) {
  if (!file.name.toLowerCase().endsWith(".gguf") || (await file.slice(0, 4).text()) !== "GGUF")
    throw Error("Choose a valid GGUF model file.");
  const label = file.name
    .slice(0, -5)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "")
    .slice(0, 48);
  let upload = "";
  const size = 2_000_000;
  try {
    for (let offset = 0; offset < file.size; offset += size) {
      signal.throwIfAborted();
      const last = offset + size >= file.size;
      progress(
        last
          ? "Registering model in Ollama…"
          : `Importing · ${Math.floor((offset / file.size) * 100)}%`,
      );
      const response = await fetch("/api/import-gguf", {
        method: "POST",
        redirect: "error",
        signal,
        headers: {
          "X-CSRFToken": csrf,
          "X-Upload": upload,
          "X-Offset": String(offset),
          "X-Size": String(file.size),
          "X-Model": label,
        },
        body: file.slice(offset, offset + size),
      });
      const data = await response.json();
      if (!response.ok) throw Error(data.error || "Model import failed.");
      if (data.model) {
        upload = "";
        return { model: String(data.model), tools: !!data.tools };
      }
      upload = data.upload;
    }
    throw Error("Incomplete transfer. Select the file again.");
  } finally {
    if (upload)
      await fetch("/api/import-gguf", {
        method: "POST",
        redirect: "error",
        headers: { "X-CSRFToken": csrf, "X-Upload": upload, "X-Cancel": "1" },
      }).catch(() => {});
  }
}
async function* readStream<T>(path: string, body: object, signal: AbortSignal): AsyncGenerator<T> {
  const stream = (await request(path, body, signal)).body;
  if (!stream) throw Error("Missing response stream.");
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      pending += value || "";
      const lines = pending.split("\n");
      pending = done ? "" : lines.pop() || "";
      for (const line of lines) if (line.trim()) yield JSON.parse(line);
      if (done) return;
    }
  } finally {
    await reader.cancel();
  }
}
export function download(name: string, text: string) {
  const href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 30000);
}
