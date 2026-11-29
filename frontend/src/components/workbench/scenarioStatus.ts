import { CASES, Cases, Cell } from "./types";

/** Compare effective model inputs, not revision numbers, reasons or rounded output. */
export function scenarioInputGroups(cells: Cell[], cases: Cases) {
  const inputs = cells.filter(cell => cell.editable).slice().sort((a, b) => a.key.localeCompare(b.key));
  const signatures = Object.fromEntries(CASES.map(name => [name, JSON.stringify(inputs.map(cell => {
    const override = cases[name][cell.key]?.value;
    return [cell.key, override == null ? cell.raw : override];
  }))]));
  return Object.fromEntries(CASES.map(name => [name, CASES.filter(other => signatures[other] === signatures[name])])) as Record<typeof CASES[number], typeof CASES>;
}
