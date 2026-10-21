import { Cases, CaseName, Cell, Edit, CASES } from "./types";

export function mergeCases(before: Cases, mine: Cases, theirs: Cases) {
  const merged: Cases = {bear: {}, base: {}, bull: {}};
  const conflicts: {scenario: CaseName; key: string; mine?: Edit; theirs?: Edit}[] = [];
  const same = (a?: Edit, b?: Edit) => {
    const ordered = (value?: Edit) => value && Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b)));
    return JSON.stringify(ordered(a)) === JSON.stringify(ordered(b));
  };
  for (const scenario of CASES) {
    const keys = Array.from(new Set([...Object.keys(before[scenario]), ...Object.keys(mine[scenario]), ...Object.keys(theirs[scenario])]));
    for (const key of keys) {
      const initial = before[scenario][key], local = mine[scenario][key], remote = theirs[scenario][key];
      const selected = same(local, initial) ? remote : local;
      if (selected) merged[scenario][key] = selected;
      if (!same(local, initial) && !same(remote, initial) && !same(local, remote)) conflicts.push({scenario, key, mine: local, theirs: remote});
    }
  }
  return {merged, conflicts};
}

export function sliderBounds(cell: Pick<Cell, "label" | "format">, current: number | null) {
  let min = 0, max = 1, step = 0.001;
  if (/Beta/i.test(cell.label)) {max = 3; step = 0.01;}
  else if (/WACC|折现|资本成本/i.test(cell.label)) {min = 0.01; max = 0.3;}
  else if (/永续|终值增长/i.test(cell.label)) {min = -0.02; max = 0.06; step = 0.0005;}
  else if (/增长/i.test(cell.label)) {min = -0.5; max = 1;}
  if (current != null && Number.isFinite(current)) {min = Math.min(min, current); max = Math.max(max, current);}
  return {min, max, step};
}
