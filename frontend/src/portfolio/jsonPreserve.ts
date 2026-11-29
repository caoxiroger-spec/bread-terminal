import type { JsonValue } from "./types";

/** 保留 JSON 数字的原始写法，避免 0.00000012 在来回序列化后变成科学计数法。 */
export function parsePreserving(text: string): { ok: true; value: JsonValue; literals: Record<string, string> } | { ok: false; error: string } {
  const parser = new Parser(text);
  try {
    const value = parser.parseValue("");
    parser.skipWs();
    if (parser.i !== text.length) return { ok: false, error: "JSON 末尾有多余内容" };
    return { ok: true, value, literals: parser.literals };
  } catch {
    return { ok: false, error: "JSON 无法解析" };
  }
}

class Parser {
  i = 0;
  readonly literals: Record<string, string> = {};

  constructor(private readonly text: string) {}

  skipWs(): void {
    while (this.i < this.text.length && /\s/.test(this.text[this.i])) this.i += 1;
  }

  parseValue(path: string): JsonValue {
    this.skipWs();
    const char = this.text[this.i];
    if (char === "{") return this.parseObject(path);
    if (char === "[") return this.parseArray(path);
    if (char === '"') return this.parseString();
    if (char === "t" || char === "f") return this.parseBoolean();
    if (char === "n") return this.parseNull();
    if (char === "-" || (char >= "0" && char <= "9")) return this.parseNumber(path);
    throw new Error("invalid json");
  }

  private parseObject(path: string): JsonValue {
    this.i += 1;
    const result: { [key: string]: JsonValue } = {};
    this.skipWs();
    if (this.text[this.i] === "}") {
      this.i += 1;
      return result;
    }
    for (;;) {
      this.skipWs();
      if (this.text[this.i] !== '"') throw new Error("invalid json");
      const key = this.parseString();
      this.skipWs();
      if (this.text[this.i] !== ":") throw new Error("invalid json");
      this.i += 1;
      const child = path ? `${path}.${key}` : key;
      result[key] = this.parseValue(child);
      this.skipWs();
      if (this.text[this.i] === ",") {
        this.i += 1;
        continue;
      }
      if (this.text[this.i] === "}") {
        this.i += 1;
        return result;
      }
      throw new Error("invalid json");
    }
  }

  private parseArray(path: string): JsonValue {
    this.i += 1;
    const result: JsonValue[] = [];
    this.skipWs();
    if (this.text[this.i] === "]") {
      this.i += 1;
      return result;
    }
    for (;;) {
      result.push(this.parseValue(`${path}.${result.length}`));
      this.skipWs();
      if (this.text[this.i] === ",") {
        this.i += 1;
        continue;
      }
      if (this.text[this.i] === "]") {
        this.i += 1;
        return result;
      }
      throw new Error("invalid json");
    }
  }

  private parseString(): string {
    this.i += 1;
    let value = "";
    while (this.i < this.text.length) {
      const char = this.text[this.i];
      if (char === '"') {
        this.i += 1;
        return value;
      }
      if (char === "\\") {
        const escaped = this.text[this.i + 1];
        const map: Record<string, string> = { '"': '"', "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" };
        if (escaped in map) {
          value += map[escaped];
          this.i += 2;
          continue;
        }
        if (escaped === "u") {
          const hex = this.text.slice(this.i + 2, this.i + 6);
          if (!/^[0-9a-fA-F]{4}$/.test(hex)) throw new Error("invalid json");
          value += String.fromCharCode(Number.parseInt(hex, 16));
          this.i += 6;
          continue;
        }
        throw new Error("invalid json");
      }
      value += char;
      this.i += 1;
    }
    throw new Error("invalid json");
  }

  private parseBoolean(): boolean {
    if (this.text.startsWith("true", this.i)) {
      this.i += 4;
      return true;
    }
    if (this.text.startsWith("false", this.i)) {
      this.i += 5;
      return false;
    }
    throw new Error("invalid json");
  }

  private parseNull(): null {
    if (!this.text.startsWith("null", this.i)) throw new Error("invalid json");
    this.i += 4;
    return null;
  }

  private parseNumber(path: string): number {
    const start = this.i;
    if (this.text[this.i] === "-") this.i += 1;
    if (this.text[this.i] === "0") this.i += 1;
    else if (this.text[this.i] >= "1" && this.text[this.i] <= "9") {
      while (this.text[this.i] >= "0" && this.text[this.i] <= "9") this.i += 1;
    } else throw new Error("invalid json");
    if (this.text[this.i] === ".") {
      this.i += 1;
      if (!(this.text[this.i] >= "0" && this.text[this.i] <= "9")) throw new Error("invalid json");
      while (this.text[this.i] >= "0" && this.text[this.i] <= "9") this.i += 1;
    }
    if (this.text[this.i] === "e" || this.text[this.i] === "E") {
      this.i += 1;
      if (this.text[this.i] === "+" || this.text[this.i] === "-") this.i += 1;
      if (!(this.text[this.i] >= "0" && this.text[this.i] <= "9")) throw new Error("invalid json");
      while (this.text[this.i] >= "0" && this.text[this.i] <= "9") this.i += 1;
    }
    const literal = this.text.slice(start, this.i);
    const value = Number(literal);
    if (!Number.isFinite(value)) throw new Error("invalid json");
    if (path) this.literals[path] = literal;
    return value;
  }
}
