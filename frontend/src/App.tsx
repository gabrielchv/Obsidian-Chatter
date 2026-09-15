import { useEffect, useRef, useState } from "react";
import {
  createConversation,
  deleteConversation,
  getConfig,
  getConversation,
  listConversations,
  type ChatConfig,
  type Conversation,
} from "./api";
import { useChat } from "./hooks/useChat";
import { ChatMessage } from "./components/ChatMessage";
import { Composer } from "./components/Composer";
import { Sidebar } from "./components/Sidebar";
import { KBPanel } from "./components/KBPanel";

const DEFAULT_FLASH_MODEL = "deepseek-v4-flash";
const DEFAULT_PRO_MODEL = "deepseek-v4-pro";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("chatter_token") ?? "");
  const [cfg, setCfg] = useState<ChatConfig | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const { messages, busy, send, clear, loadHistory } = useChat(token || undefined);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    getConfig(token || undefined)
      .then((c) => {
        if (!cancelled) setCfg(c);
      })
      .catch(() => {
        if (!cancelled) setCfg(null);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  useEffect(() => {
    if (!token.trim()) return;
    let cancelled = false;
    listConversations(token.trim())
      .then((list) => {
        if (!cancelled) setConversations(list);
      })
      .catch(() => {
        if (!cancelled) setConversations([]);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  useEffect(() => {
    listRef.current?.lastElementChild?.scrollIntoView({ block: "end" });
  }, [messages]);

  function handleTokenChange(value: string) {
    setToken(value);
    localStorage.setItem("chatter_token", value);
  }

  async function handleNew() {
    if (!token.trim()) return;
    const c = await createConversation(token.trim());
    setCurrentId(c.id);
    setConversations((prev) => [...prev, c]);
    clear();
  }

  async function handleSelect(id: string) {
    if (id === currentId) return;
    if (!token.trim()) return;
    const c = await getConversation(token.trim(), id);
    clear();
    loadHistory(c.messages);
    setCurrentId(id);
  }

  async function handleDelete(id: string) {
    if (!token.trim()) return;
    await deleteConversation(token.trim(), id);
    setConversations((prev) => prev.filter((x) => x.id !== id));
    if (id === currentId) {
      setCurrentId(null);
      clear();
    }
  }

  async function handleSend(text: string, opts: { model?: string; effort?: string; agent?: string }) {
    if (!token.trim()) return;
    if (!currentId) {
      const c = await createConversation(token.trim());
      setCurrentId(c.id);
      setConversations((prev) => [...prev, c]);
      await send(text, { ...opts, conversationId: c.id });
      return;
    }
    await send(text, { ...opts, conversationId: currentId });
  }

  return (
    <div className="flex h-screen bg-gray-950 text-gray-100">
      <Sidebar
        conversations={conversations}
        currentId={currentId}
        busy={busy}
        onNew={handleNew}
        onSelect={handleSelect}
        onDelete={handleDelete}
      />
      <div className="flex-1 flex flex-col min-w-0">
        <header className="flex items-center gap-4 border-b border-gray-800 px-4 py-2">
          <span className="text-lg font-bold">Chatter</span>
          <span className="text-xs text-gray-500">{busy ? "working…" : "idle"}</span>
          <input
            type="password"
            placeholder="token"
            autoComplete="off"
            value={token}
            onChange={(e) => handleTokenChange(e.target.value)}
            className="w-48 rounded-lg border border-gray-700 bg-gray-800 px-2 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          {cfg ? (
            <span className="ml-auto flex items-center gap-2 text-xs text-gray-400">
              <span>{cfg.model}</span>
              {cfg.web_search ? (
                <span className="rounded-full bg-gray-800 px-2 py-0.5 text-[10px] text-gray-300">web search</span>
              ) : null}
            </span>
          ) : (
            <span className="ml-auto text-xs text-gray-600">enter token</span>
          )}
        </header>
        <div ref={listRef} className="flex-1 overflow-y-auto">
          {messages.map((m) => (
            <ChatMessage key={m.id} message={m} />
          ))}
        </div>
        <footer className="border-t border-gray-800 px-4 py-3">
          <Composer
            onSend={handleSend}
            busy={busy}
            models={cfg?.models ?? { flash: cfg?.model ?? DEFAULT_FLASH_MODEL, pro: DEFAULT_PRO_MODEL }}
            efforts={cfg?.efforts ?? ["low", "high", "max"]}
            defaultEffort={cfg?.default_effort ?? "low"}
            agents={cfg?.agents ?? ["chat"]}
          />
        </footer>
      </div>
      <KBPanel token={token.trim()} />
    </div>
  );
}
