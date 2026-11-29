"use client";

import { useEffect, useState } from "react";
import { commitDecimal, decimalDraft } from "@/portfolio/money";

/** 数字在输入过程中保留草稿，离开输入框后再校验。 */
export default function DraftNumber({
  label,
  aria,
  value,
  onValue,
  placeholder,
  min,
  max,
  allowEmpty = true,
}: {
  label?: string;
  aria: string;
  value: number | null | undefined;
  onValue: (value: number | null) => void;
  placeholder?: string;
  min?: number;
  max?: number;
  allowEmpty?: boolean;
}) {
  const [text, setText] = useState(value == null ? "" : String(value));
  const [focused, setFocused] = useState(false);
  useEffect(() => {
    if (!focused) setText(value == null ? "" : String(value));
  }, [focused, value]);
  const input = <input
    className="pf-control"
    aria-label={aria}
    placeholder={placeholder}
    value={text}
    onFocus={() => setFocused(true)}
    onBlur={() => {
      setFocused(false);
      const committed = commitDecimal(text, { min, max });
      if (!committed.ok || (committed.value == null && !allowEmpty)) {
        setText(value == null ? "" : String(value));
        return;
      }
      onValue(committed.value);
      setText(committed.value == null ? "" : String(committed.value));
    }}
    onChange={(event) => {
      const draft = decimalDraft(event.target.value);
      if (!draft.accept && event.target.value !== "") return;
      setText(event.target.value);
    }}
  />;
  if (!label) return input;
  return <label>{label}{input}</label>;
}
