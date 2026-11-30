export const base = import.meta.env.VITE_API_BASE_URL || "/api";
export async function api(path, body, method) {
  const form = body instanceof FormData;
  const response = await fetch(base + path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers:
      form || body === undefined ? {} : { "Content-Type": "application/json" },
    body: form ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(path.startsWith("/paper/scale/") && body !== undefined ? 900000 : 180000),
  });
  const data = await response.json();
  if (!response.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail),
    );
  return data;
}
export function exportFile(name, items) {
  const csv = name.endsWith(".csv");
  const quote = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const keys = Object.keys(items?.[0] || {});
  const text = csv
    ? [
        keys.map(quote).join(","),
        ...items.map((r) => keys.map((k) => quote(r[k])).join(",")),
      ].join("\r\n")
    : JSON.stringify(items, null, 2);
  const url = URL.createObjectURL(
    new Blob([text], { type: csv ? "text/csv" : "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
