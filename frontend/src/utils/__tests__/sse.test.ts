import { describe, expect, it } from "vitest";
import { parseSseData, takeSseBlocks } from "@/utils/sse";

describe("takeSseBlocks", () => {
  it("splits on LF and CRLF blank lines and flushes a trailing block", () => {
    const crlf = takeSseBlocks("data: {\"type\":\"status\"}\r\n\r\ndata: {\"type\":\"partial\"}");
    expect(crlf.blocks).toEqual(['data: {"type":"status"}']);
    expect(crlf.rest).toBe('data: {"type":"partial"}');

    const flushed = takeSseBlocks(crlf.rest, true);
    expect(flushed.blocks).toEqual(['data: {"type":"partial"}']);
    expect(flushed.rest).toBe("");
  });

  it("parses a flushed JSON data line", () => {
    const { blocks } = takeSseBlocks('data: {"type":"result","data":{"ok":true}}', true);
    expect(parseSseData(blocks[0])).toEqual({ type: "result", data: { ok: true } });
  });
});
