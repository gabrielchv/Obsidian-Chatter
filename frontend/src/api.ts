export type Role = "user" | "assistant";

export interface ChatMessage {
  role: Role;
  content: string;
}

export type StreamEvent =
  | { type: "start" }
  | { type: "reasoning"; content: string }
  | { type: "text"; content: string }
  | { type: "tool_start"; tool: string; arguments: Record<string, unknown> }
  | { type: "tool_result"; tool: string; summary: string; result: Record<string, unknown> }
  | { type: "sources"; items: { url: string; title: string }[] }
  | { type: "error"; content: string }
  | { type: "done" };

export interface ChatConfig {
  model: string;
  web_search: boolean;
  vault_git: boolean;
  vault_dir: string;
  index_size: number;
  models?: Record<string, string>;
  efforts?: string[];
  default_effort?: string;
  agents?: string[];
}

export interface ChatOptions {
  history?: ChatMessage[];
  model?: string;
  effort?: string;
  agent?: string;
  conversationId?: string;
}

export interface ChangeItem {
  path: string;
  kind: string;
  before?: string;
  after?: string;
  commit?: string;
}

export interface Conversation {
  id: string;
  title: string;
  created?: string;
  updated?: string;
}

export interface NoteItem {
  path: string;
  title?: string;
}

export interface GitLogEntry {
  hash: string;
  subject: string;
  date?: string;
}

function headers(token?: string): HeadersInit {
  const h: Record<string, string> = { "Content-Type": "application/json" };
  if (token) h["Authorization"] = `Bearer ${token}`;
  return h;
}

async function check(res: Response): Promise<Response> {
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }
  return res;
}

export async function getConfig(token?: string): Promise<ChatConfig> {
  const res = await check(await fetch("/config", { headers: headers(token) }));
  return (await res.json()) as ChatConfig;
}

export async function streamChat(
  message: string,
  opts: ChatOptions,
  token: string | undefined,
  onEvent: (ev: StreamEvent) => void,
): Promise<string> {
  const body: Record<string, unknown> = { message };
  if (opts.history !== undefined) body["history"] = opts.history;
  if (opts.model !== undefined) body["model"] = opts.model;
  if (opts.effort !== undefined) body["effort"] = opts.effort;
  if (opts.agent !== undefined) body["agent"] = opts.agent;
  if (opts.conversationId !== undefined) body["conversation_id"] = opts.conversationId;

  const res = await check(
    await fetch("/chat", { method: "POST", headers: headers(token), body: JSON.stringify(body) }),
  );

  if (!res.body) {
    throw new Error("HTTP 0: no response body");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let fullText = "";

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      if (!chunk.startsWith("data:")) continue;
      const raw = chunk.slice(5).trim();
      if (!raw) continue;
      try {
        const ev = JSON.parse(raw) as StreamEvent;
        onEvent(ev);
        if (ev.type === "text") fullText += ev.content;
      } catch {
        // skip malformed line
      }
    }
  }

  return fullText;
}

export async function getChanges(token: string): Promise<{ changes: ChangeItem[] }> {
  const res = await check(await fetch("/changes", { headers: headers(token) }));
  return (await res.json()) as { changes: ChangeItem[] };
}

export async function undoLast(token: string): Promise<{ ok: boolean; head?: string; error?: string }> {
  const res = await check(await fetch("/undo", { method: "POST", headers: headers(token) }));
  return (await res.json()) as { ok: boolean; head?: string; error?: string };
}

export async function listConversations(token: string): Promise<Conversation[]> {
  const res = await check(await fetch("/conversations", { headers: headers(token) }));
  return ((await res.json()) as { conversations: Conversation[] }).conversations;
}

export async function createConversation(token: string, title?: string): Promise<Conversation> {
  const res = await check(
    await fetch("/conversations", {
      method: "POST",
      headers: headers(token),
      body: JSON.stringify(title !== undefined ? { title } : {}),
    }),
  );
  return (await res.json()) as Conversation;
}

export async function getConversation(
  token: string,
  id: string,
): Promise<{ id: string; title: string; messages: ChatMessage[] }> {
  const res = await check(await fetch(`/conversations/${encodeURIComponent(id)}`, { headers: headers(token) }));
  return (await res.json()) as { id: string; title: string; messages: ChatMessage[] };
}

export async function deleteConversation(token: string, id: string): Promise<void> {
  await check(await fetch(`/conversations/${encodeURIComponent(id)}`, { method: "DELETE", headers: headers(token) }));
}

export async function listNotes(token: string): Promise<NoteItem[]> {
  const res = await check(await fetch("/notes", { headers: headers(token) }));
  return ((await res.json()) as { notes: NoteItem[] }).notes;
}

export async function getNote(token: string, path: string): Promise<{ path: string; content: string }> {
  const res = await check(await fetch(`/notes/${encodeURIComponent(path)}`, { headers: headers(token) }));
  return (await res.json()) as { path: string; content: string };
}

export async function getGitLog(token: string, limit?: number): Promise<GitLogEntry[]> {
  const q = limit !== undefined ? `?limit=${limit}` : "";
  const res = await check(await fetch(`/gitlog${q}`, { headers: headers(token) }));
  return ((await res.json()) as { commits: GitLogEntry[] }).commits;
}
