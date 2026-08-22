import { useEffect, useState } from "react";
import type { ChangeItem, GitLogEntry, NoteItem } from "../api";
import { getChanges, getGitLog, getNote, listNotes, undoLast } from "../api";

const kindStyles: Record<string, string> = {
  created: "bg-green-900/50 text-green-400",
  appended: "bg-blue-900/50 text-blue-400",
  edited: "bg-amber-900/50 text-amber-400",
};

export function KBPanel({ token }: { token: string }) {
  const [tab, setTab] = useState<"notes" | "changes">("notes");
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [noteQuery, setNoteQuery] = useState("");
  const [selectedNote, setSelectedNote] = useState<{ path: string; content: string } | null>(null);
  const [notesLoading, setNotesLoading] = useState(false);
  const [changes, setChanges] = useState<ChangeItem[]>([]);
  const [gitlog, setGitlog] = useState<GitLogEntry[] | null>(null);
  const [undoMsg, setUndoMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!token) {
      setError("enter token");
      return;
    }
    let cancelled = false;
    setNotesLoading(true);
    setError("");
    Promise.all([listNotes(token), getChanges(token)])
      .then(([notesRes, changesRes]) => {
        if (cancelled) return;
        setNotes(notesRes);
        setChanges(changesRes.changes);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (!cancelled) setNotesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function loadGitLog() {
    if (gitlog) {
      setGitlog(null);
      return;
    }
    try {
      const entries = await getGitLog(token, 20);
      setGitlog(entries);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function openNote(path: string) {
    try {
      const note = await getNote(token, path);
      setSelectedNote(note);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function handleUndo() {
    try {
      const res = await undoLast(token);
      if (res.ok) {
        setUndoMsg(`undone: ${res.head ?? ""}`);
      } else {
        setUndoMsg(res.error ?? "undo failed");
      }
      const changesRes = await getChanges(token);
      setChanges(changesRes.changes);
    } catch (e: unknown) {
      setUndoMsg(e instanceof Error ? e.message : String(e));
    }
  }

  const filteredNotes = notes.filter((n) => n.path.toLowerCase().includes(noteQuery.toLowerCase()));

  const kindClass = (kind: string) => kindStyles[kind] ?? "bg-gray-800 text-gray-400";

  return (
    <div className="w-80 shrink-0 h-full flex flex-col border-l border-gray-800 bg-gray-900">
      <div className="flex border-b border-gray-800">
        <button
          onClick={() => setTab("notes")}
          className={`flex-1 px-3 py-2 text-sm ${tab === "notes" ? "bg-gray-800 text-gray-100" : "text-gray-400 hover:bg-gray-800/50"}`}
        >
          Notes
        </button>
        <button
          onClick={() => setTab("changes")}
          className={`flex-1 px-3 py-2 text-sm ${tab === "changes" ? "bg-gray-800 text-gray-100" : "text-gray-400 hover:bg-gray-800/50"}`}
        >
          Changes
        </button>
      </div>

      {!token && <div className="px-3 py-2 text-xs text-gray-500">enter token</div>}
      {error && <div className="px-3 py-2 text-xs text-red-400">{error}</div>}

      {tab === "notes" ? (
        <div className="flex-1 flex flex-col min-h-0">
          <div className="p-2">
            <input
              value={noteQuery}
              onChange={(e) => setNoteQuery(e.target.value)}
              placeholder="filter notes…"
              className="w-full px-3 py-1.5 text-sm bg-gray-800 text-gray-200 border border-gray-700 rounded-lg focus:outline-none focus:border-gray-500 placeholder:text-gray-500"
            />
          </div>
          <div className="flex-1 overflow-y-auto min-h-0">
            {notesLoading ? (
              <div className="px-3 py-2 text-xs text-gray-500">Loading…</div>
            ) : filteredNotes.length === 0 ? (
              <div className="px-3 py-2 text-xs text-gray-500">No notes</div>
            ) : (
              <ul className="space-y-1 px-2 pb-2">
                {filteredNotes.map((n) => {
                  const active = selectedNote?.path === n.path;
                  return (
                    <li key={n.path}>
                      <button
                        onClick={() => openNote(n.path)}
                        className={`w-full text-left truncate px-3 py-1.5 text-sm rounded-lg ${
                          active ? "bg-gray-800 text-gray-100" : "text-gray-400 hover:bg-gray-800/50"
                        }`}
                      >
                        {n.title || n.path}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          {selectedNote && (
            <div className="border-t border-gray-800 p-2">
              <pre className="whitespace-pre-wrap font-mono text-xs text-gray-300 bg-gray-950 rounded-lg p-2 overflow-auto max-h-40">
                {selectedNote.content}
              </pre>
            </div>
          )}
        </div>
      ) : (
        <div className="flex-1 flex flex-col min-h-0">
          <div className="p-2 space-y-2 border-b border-gray-800">
            <button
              onClick={handleUndo}
              className="w-full px-3 py-1.5 text-sm text-gray-200 bg-gray-800 hover:bg-gray-700 rounded-lg"
            >
              Undo last
            </button>
            {undoMsg && <div className="text-xs text-gray-400">{undoMsg}</div>}
            <button
              onClick={loadGitLog}
              className="w-full px-3 py-1.5 text-sm text-gray-400 hover:bg-gray-800/50 rounded-lg"
            >
              {gitlog ? "hide git log" : "show git log"}
            </button>
            {gitlog && (
              <div className="text-xs font-mono space-y-1 bg-gray-950 rounded-lg p-2 overflow-auto max-h-40">
                {gitlog.map((entry) => (
                  <div key={entry.hash} className="flex gap-2">
                    <span className="text-gray-500 shrink-0">{entry.hash.slice(0, 7)}</span>
                    <span className="text-gray-300">{entry.subject}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="flex-1 overflow-y-auto min-h-0">
            {changes.length === 0 ? (
              <div className="px-3 py-2 text-xs text-gray-500">No changes</div>
            ) : (
              <ul className="space-y-2 px-3 py-2">
                {changes.map((c, i) => (
                  <li key={`${c.path}-${i}`} className="font-mono text-xs space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="text-gray-200">{c.path}</span>
                      <span className={`px-1.5 py-0.5 rounded text-xs ${kindClass(c.kind)}`}>{c.kind}</span>
                    </div>
                    {c.before && c.after && c.before !== c.after && (
                      <div className="text-gray-400 truncate">- {c.before}</div>
                    )}
                    {c.after && <div className="text-gray-300 truncate">+ {c.after}</div>}
                    {c.commit && <div className="text-gray-500">{c.commit}</div>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
