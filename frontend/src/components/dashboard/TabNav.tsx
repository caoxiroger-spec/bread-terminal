"use client";

const tabs = [
  "Overview",
  "DCF Model",
];

interface Props {
  active?: string;
  onChange?: (t: string) => void;
}

export default function TabNav({ active = "Overview", onChange }: Props) {
  return (
    <div aria-label="旧版研究视图" className="phone-dashboard-tabs flex items-center gap-1 border-b border-terminal-border overflow-x-auto no-scrollbar">
      {tabs.map((t) => (
        <button
          key={t}
          onClick={() => onChange?.(t)}
          aria-pressed={active === t}
          className={[
            "px-4 py-2.5 text-xs font-semibold whitespace-nowrap border-b-2 transition-colors",
            active === t
              ? "text-terminal-accent border-terminal-accent"
              : "text-terminal-muted border-transparent hover:text-terminal-text hover:border-terminal-border",
          ].join(" ")}
        >
          {t}
        </button>
      ))}
    </div>
  );
}
