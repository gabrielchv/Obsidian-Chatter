import type { ReactNode } from "react";

import type { SourceItem } from "../hooks/useChat";

export function SourcesList({ sources }: { sources: SourceItem[] }): ReactNode | null {
  if (sources.length === 0) {
    return null;
  }

  return (
    <details className="mt-1">
      <summary className="cursor-pointer text-xs text-gray-400 hover:text-gray-200">
        Sources ({sources.length})
      </summary>
      <ol className="space-y-1">
        {sources.map((source, index) => (
          <li key={index}>
            <span>{index + 1}. </span>
            <a
              href={source.url}
              target="_blank"
              rel="noreferrer"
              className="text-blue-400 hover:underline text-sm"
            >
              {source.title || source.url}
            </a>
          </li>
        ))}
      </ol>
    </details>
  );
}
