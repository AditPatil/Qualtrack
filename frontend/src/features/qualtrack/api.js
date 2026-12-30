// getRandomValues also works over HTTP on the local network.
export function newRequestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export async function qualtrackRequest(path, { method = "GET", body, signal } = {}) {
  const multipart = body instanceof FormData;
  const response = await fetch("/api/qualtrack" + path, {
    method, signal,
    headers: body && !multipart ? { "Content-Type": "application/json" } : undefined,
    body: multipart ? body : body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return null;

  const isJson = response.headers.get("content-type")?.includes("application/json");
  let data;
  if (isJson) {
    try {
      data = await response.json();
    } catch (error) {
      if (error.name !== "SyntaxError") throw error;
    }
  }

  if (response.status === 404 && path.startsWith("/complaints") &&
      (data?.detail === "Not Found" || !data)) {
    throw new Error("The complaint import API is unavailable. Restart the QualTrack backend to load the current version.");
  }
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail[0]?.msg : data?.detail;
    throw new Error(typeof detail === "string"
      ? detail : "The QualTrack server returned HTTP " + response.status + ".");
  }
  if (data === undefined) {
    throw new Error("The QualTrack server returned an empty or invalid response.");
  }
  return data;
}
