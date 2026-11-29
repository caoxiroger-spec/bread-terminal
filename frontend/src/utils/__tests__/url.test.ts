import { describe, expect, it } from "vitest";
import { safeExternalUrl } from "@/utils/url";

describe("safeExternalUrl", () => {
  it("allows http and https URLs", () => {
    expect(safeExternalUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeExternalUrl("http://example.com/a")).toBe("http://example.com/a");
  });

  it("rejects javascript and other non-http protocols", () => {
    expect(safeExternalUrl("javascript:alert(1)")).toBeNull();
    expect(safeExternalUrl("data:text/html;base64,AAAA")).toBeNull();
    expect(safeExternalUrl("file:///etc/passwd")).toBeNull();
    expect(safeExternalUrl("vbscript:msgbox(1)")).toBeNull();
  });

  it("rejects relative, protocol-relative, and empty values", () => {
    expect(safeExternalUrl("/relative")).toBeNull();
    expect(safeExternalUrl("//evil.example/path")).toBeNull();
    expect(safeExternalUrl("")).toBeNull();
    expect(safeExternalUrl("   ")).toBeNull();
    expect(safeExternalUrl(null)).toBeNull();
    expect(safeExternalUrl(undefined)).toBeNull();
  });
});
