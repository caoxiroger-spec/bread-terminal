/** Split an SSE buffer on blank lines, accepting LF and CRLF separators. */
export function takeSseBlocks(buffer: string, flush = false): { blocks: string[]; rest: string } {
  const normalized = buffer.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  if (flush) {
    const blocks = normalized.split("\n\n").filter((block) => block !== "");
    return { blocks, rest: "" };
  }
  const parts = normalized.split("\n\n");
  const rest = parts.pop() ?? "";
  return { blocks: parts, rest };
}

export function parseSseData(block: string): unknown | undefined {
  const line = block.split("\n").find((item) => item.startsWith("data:"));
  if (!line) return undefined;
  try {
    return JSON.parse(line.slice(5).trim());
  } catch {
    return undefined;
  }
}
