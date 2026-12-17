import { useCallback, useRef, useState } from "react";
import { streamChat, type ChatMessage, type Role } from "../api";

export interface ToolChip {
  tool: string;
  status: "running" | "done";
  summary?: string;
}

export interface SourceItem {
  url: string;
  title: string;
}

export interface DisplayMessage {
  id: string;
  role: Role;
  content: string;
  reasoning: string;
  tools: ToolChip[];
  sources: SourceItem[];
  error?: string;
}

export interface SendOpts {
  model?: string;
  effort?: string;
  agent?: string;
  conversationId?: string;
}

export interface UseChat {
  messages: DisplayMessage[];
  busy: boolean;
  send: (text: string, opts: SendOpts) => Promise<void>;
  clear: () => void;
  loadHistory: (items: ChatMessage[]) => void;
}

export function useChat(token: string | undefined): UseChat {
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const lastAssistantIdRef = useRef<string | null>(null);

  const send = useCallback(
    async (text: string, opts: SendOpts): Promise<void> => {
      const userMsg: DisplayMessage = {
        id: crypto.randomUUID(),
        role: "user",
        content: text,
        reasoning: "",
        tools: [],
        sources: [],
      };
      const assistantMsg: DisplayMessage = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: "",
        reasoning: "",
        tools: [],
        sources: [],
      };
      const next = [...messages, userMsg, assistantMsg];
      // Prior turns only: the current message is sent separately as `message`,
      // and run_turn appends it after the history. Building history from `next`
      // included the new user message, so the model received it twice as
      // consecutive user turns.
      const history: ChatMessage[] = messages
        .filter((m) => m.role !== "assistant" || m.content.length > 0)
        .map((m) => ({ role: m.role, content: m.content }));

      lastAssistantIdRef.current = assistantMsg.id;
      setMessages(next);
      setBusy(true);

      try {
        await streamChat(
          text,
          { ...opts, history },
          token,
          (ev) => {
            setMessages((prev) => {
              const id = lastAssistantIdRef.current;
              if (id === null) return prev;
              const idx = prev.findIndex((m) => m.id === id);
              if (idx === -1) return prev;
              const msg = prev[idx];
              let updated: DisplayMessage = msg;
              switch (ev.type) {
                case "start":
                case "done":
                  break;
                case "reasoning":
                  updated = { ...msg, reasoning: msg.reasoning + ev.content };
                  break;
                case "text":
                  updated = { ...msg, content: msg.content + ev.content };
                  break;
                case "tool_start":
                  updated = {
                    ...msg,
                    tools: [...msg.tools, { tool: ev.tool, status: "running" as const }],
                  };
                  break;
                case "tool_result": {
                  const tools = msg.tools.slice();
                  for (let i = tools.length - 1; i >= 0; i--) {
                    if (tools[i].tool === ev.tool && tools[i].status === "running") {
                      tools[i] = { tool: ev.tool, status: "done", summary: ev.summary };
                      break;
                    }
                  }
                  updated = { ...msg, tools };
                  break;
                }
                case "sources":
                  updated = { ...msg, sources: ev.items };
                  break;
                case "error":
                  updated = { ...msg, error: ev.content };
                  break;
              }
              const copy = prev.slice();
              copy[idx] = updated;
              return copy;
            });
          },
        );
      } catch (e) {
        setMessages((prev) => {
          const id = lastAssistantIdRef.current;
          if (id === null) return prev;
          const idx = prev.findIndex((m) => m.id === id);
          if (idx === -1) return prev;
          const copy = prev.slice();
          copy[idx] = { ...copy[idx], error: String(e) };
          return copy;
        });
      } finally {
        setBusy(false);
      }
    },
    [messages, token],
  );

  const clear = useCallback(() => {
    lastAssistantIdRef.current = null;
    setMessages([]);
  }, []);

  const loadHistory = useCallback((items: ChatMessage[]) => {
    setMessages(
      items.map((m) => ({
        id: crypto.randomUUID(),
        role: m.role,
        content: m.content,
        reasoning: "",
        tools: [],
        sources: [],
      })),
    );
  }, []);

  return { messages, busy, send, clear, loadHistory };
}
