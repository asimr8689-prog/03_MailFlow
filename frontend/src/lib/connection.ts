export function validateConnection(url: string, key: string): string | null {
  let parsed: URL;
  try {
    parsed = new URL(url.trim());
  } catch {
    return "Enter the full API address, for example http://localhost:8000.";
  }
  if (!["http:", "https:"].includes(parsed.protocol)) return "The API address must start with http:// or https://.";
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname);
  if (parsed.protocol === "http:" && !local) return "Use https:// for any server other than this computer, so the key is not sent in clear text.";
  if (!key.trim()) return "Enter an API key.";
  if (/[^\x21-\x7e]/.test(key.trim())) return "The key contains spaces or unsupported characters.";
  return null;
}
