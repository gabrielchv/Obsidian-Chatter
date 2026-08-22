import type { DisplayMessage } from "../hooks/useChat";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

function truncate(s: string, n: number): string {
  return s.length > n ? `${s.slice(0, n)}…` : s;
}

export function ChatMessage({ message }: { message: DisplayMessage }) {
  if (message.role === "user") {
    return (
      <div className="py-4 px-4">
        <div className="ml-auto max-w-[85%] bg-blue-600 text-white rounded-2xl px-4 py-2 whitespace-pre-wrap">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="py-4 px-4 space-y-2">
      {message.reasoning ? (
        <details className="group text-sm">
          <summary className="flex cursor-pointer list-none select-none items-center gap-1 text-gray-400 hover:text-gray-200 [&::-webkit-details-marker]:hidden">
            <span className="inline-block transition-transform group-open:rotate-90">▸</span>
            Thinking
          </summary>
          <div className="mt-1 whitespace-pre-wrap font-mono text-xs text-gray-400">{message.reasoning}</div>
        </details>
      ) : null}

      {message.tools.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {message.tools.map((chip, i) => (
            <span
              key={i}
              className="inline-flex items-center gap-1 rounded-full bg-gray-800 px-2 py-0.5 text-xs text-gray-300"
            >
              <span>{chip.tool}</span>
              {chip.status === "running" ? (
                <span className="animate-pulse">…</span>
              ) : (
                <span className="text-green-400">✓</span>
              )}
              {chip.summary ? <span className="text-gray-500">{truncate(chip.summary, 60)}</span> : null}
            </span>
          ))}
        </div>
      ) : null}

      {message.content ? (
        <div className="text-gray-100 leading-relaxed">
          <ReactMarkdown remarkPlugins={[remarkGfm]} className="break-words space-y-2">
            {message.content}
          </ReactMarkdown>
        </div>
      ) : null}

      {message.sources.length > 0 ? (
        <details className="text-sm">
          <summary className="cursor-pointer list-none select-none text-gray-400 hover:text-gray-200 [&::-webkit-details-marker]:hidden">
            Sources ({message.sources.length})
          </summary>
          <ul className="mt-1 space-y-1">
            {message.sources.map((s, i) => (
              <li key={i}>
                <a href={s.url} target="_blank" rel="noreferrer" className="text-blue-400 hover:underline">
                  [{i + 1}] {s.title}
                </a>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {message.error ? (
        <div className="rounded-lg border border-red-900 bg-red-950/40 px-3 py-2 text-sm text-red-400">
          {message.error}
        </div>
      ) : null}
    </div>
  );
}
