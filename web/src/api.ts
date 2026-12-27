export interface Profile {
  revision: string;
  id: number;
  name: string;
  provider: "openai" | "anthropic" | "gemini" | "openrouter" | "ollama" | "compatible";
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
  lite?: boolean;
  downloads?: Record<string, string>;
  chats: { id: number; title: string; updated: string }[];
  servers: Server[];
  profiles: Profile[];
  quick_models: (Omit<Profile, "id"> & { id: string })[];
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
