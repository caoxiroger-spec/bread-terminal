"use client";
import { useEffect, useState } from "react";
import { editNumericDisplay, formatFinancialInput, parseNumericInput } from "./types";

export default function NumberInput({ value, percent, name, onChange }: { value: number | null; percent: boolean; name: string; onChange: (value: number) => void }) {
  const display = (v: number | null, focused = false) => {
    if (percent || focused) return editNumericDisplay(v, percent);
    return formatFinancialInput(v);
  };
  const [focused, setFocused] = useState(false);
  const [text, setText] = useState(display(value, false));
  useEffect(() => { if (!focused) setText(display(value, false)); }, [value, percent]);
  const commit = (next: string) => {
    const parsed = parseNumericInput(next);
    if (parsed == null) return;
    const stored = parsed / (percent ? 100 : 1);
    if (value != null && stored === value) return;
    onChange(stored);
    return stored;
  };
  return <input aria-label={name} inputMode="decimal" value={text}
    onFocus={() => { setFocused(true); setText(display(value, true)); }}
    onChange={(event) => { const next = event.target.value; setText(next); commit(next); }}
    onBlur={() => {
      setFocused(false);
      const parsed = parseNumericInput(text);
      if (parsed == null) { setText(display(value, false)); return; }
      const stored = parsed / (percent ? 100 : 1);
      setText(percent ? editNumericDisplay(stored, true) : formatFinancialInput(stored));
    }}
  />;
}
