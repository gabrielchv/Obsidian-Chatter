import type { Conversation } from "../api";

export interface SidebarProps {
  conversations: Conversation[];
  currentId: string | null;
  busy: boolean;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

export function Sidebar(props: SidebarProps) {
  const { conversations, currentId, busy, onNew, onSelect, onDelete } = props;

  return (
    <nav className="w-64 shrink-0 h-full flex flex-col border-r border-gray-800 bg-gray-900">
      <div className="p-2">
        <button
          onClick={onNew}
          disabled={busy}
          className="w-full text-left px-3 py-2 text-sm text-gray-200 hover:bg-gray-800 rounded-lg disabled:opacity-50 disabled:cursor-not-allowed"
        >
          + New chat
        </button>
      </div>
      <div className="flex-1 overflow-y-auto space-y-1 p-2">
        {conversations.length === 0 ? (
          <div className="text-xs text-gray-500 px-3">No conversations yet</div>
        ) : (
          conversations.map((c) => {
            const active = c.id === currentId;
            const title = c.title.trim() !== "" ? c.title : c.id;
            return (
              <div key={c.id} className="group flex items-center">
                <button
                  onClick={() => onSelect(c.id)}
                  className={`flex-1 truncate text-left px-3 py-2 text-sm rounded-lg ${
                    active ? "bg-gray-800 text-gray-100" : "text-gray-400 hover:bg-gray-800/50"
                  }`}
                >
                  {title}
                </button>
                <button
                  aria-label={`Delete ${title}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(c.id);
                  }}
                  className="mr-1 opacity-0 group-hover:opacity-100 text-gray-500 hover:text-red-400 px-1.5 py-1 rounded text-sm"
                >
                  ×
                </button>
              </div>
            );
          })
        )}
      </div>
    </nav>
  );
}
