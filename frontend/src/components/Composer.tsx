import { type FormEvent, useRef, useState } from "react";

export interface ComposerProps {
  onSend: (text: string, opts: { model?: string; effort?: string; agent?: string }) => void;
  busy: boolean;
  models: Record<string, string>;
  efforts: string[];
  defaultEffort: string;
  agents: string[];
}

export function Composer(props: ComposerProps) {
  const modelKeys = Object.keys(props.models);
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [model, setModel] = useState(modelKeys[0] ?? "");
  const [effort, setEffort] = useState(props.defaultEffort);
  const [agent, setAgent] = useState(props.agents[0] ?? "");

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmed = text.trim();
    if (trimmed === "" || props.busy) return;
    props.onSend(trimmed, { model, effort, agent });
    setText("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  }

  function handleInput(e: FormEvent<HTMLTextAreaElement>) {
    const el = e.currentTarget;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 8 * 24)}px`;
    setText(el.value);
  }

  const selectClass =
    "bg-gray-800 text-gray-200 text-xs rounded-lg px-2 py-1 border border-gray-700 disabled:opacity-40";

  return (
    <form onSubmit={handleSubmit} className="space-y-2">
      <div className="flex gap-3">
        <label className="flex items-center gap-1 text-xs text-gray-500">
          model
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            disabled={props.busy}
            className={selectClass}
          >
            {modelKeys.map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1 text-xs text-gray-500">
          effort
          <select
            value={effort}
            onChange={(e) => setEffort(e.target.value)}
            disabled={props.busy}
            className={selectClass}
          >
            {props.efforts.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1 text-xs text-gray-500">
          agent
          <select
            value={agent}
            onChange={(e) => setAgent(e.target.value)}
            disabled={props.busy}
            className={selectClass}
          >
            {props.agents.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex items-end gap-2">
        <textarea
          ref={textareaRef}
          value={text}
          onInput={handleInput}
          rows={1}
          placeholder="Message"
          className="flex-1 resize-none bg-gray-800 text-gray-100 rounded-xl px-3 py-2 border border-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500"
        />
        <button
          type="submit"
          disabled={props.busy}
          className="bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white rounded-xl px-4 py-2"
        >
          Send
        </button>
      </div>
    </form>
  );
}
