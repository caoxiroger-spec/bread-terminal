export function safeExternalUrl(url?: string | null): string | null {
  if (url == null) return null;
  const value = url.trim();
  if (!value) return null;
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}
