import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8");

describe("planner typography contrast", () => {
  it("forces filled planner inputs to a light value color on a dark field", () => {
    expect(css).toMatch(/\.pf-page input:not\(\[type="checkbox"\]\):not\(\[type="range"\]\):not\(\[type="file"\]\)[\s\S]*?color:\s*#f4f8fc/);
    expect(css).toMatch(/\.pf-control[\s\S]*?-webkit-text-fill-color:\s*#f4f8fc/);
    expect(css).toMatch(/\.pf-page input::placeholder[\s\S]*?color:\s*#8fa6bc/);
    expect(css).toMatch(/\.pf-control::placeholder[\s\S]*?-webkit-text-fill-color:\s*#8fa6bc/);
    const value = css.indexOf("color: #f4f8fc");
    const mutedNote = css.indexOf(".pf-banner p, .pf-note");
    expect(value).toBeGreaterThan(-1);
    expect(css).toContain("background: #0b1724");
  });

  it("keeps the three-stage planner layout rules for desktop and phone", () => {
    expect(css).toContain(".pf-nav-trio");
    expect(css).toContain("grid-template-columns: repeat(3, minmax(0, 1fr))");
    expect(css).toContain(".pf-holdings-list");
    expect(css).toContain(".pf-adjust-card");
    expect(css).toContain(".pf-glyph-badge");
    expect(css).toMatch(/@media \(max-width: 900px\)[\s\S]*\.pf-nav-trio \{ grid-template-columns: 1fr; \}/);
  });
});
