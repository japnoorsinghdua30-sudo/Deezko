const BASE = "/api/v1";
const cache = new Map();
const CACHE_MS = 60_000;

export class QueueLessError extends Error {
  constructor(message, status = 0, code = "") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request(path, { body, signal, token, method = body === undefined ? "GET" : "POST" } = {}) {
  let response;
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: signal ?? AbortSignal.timeout(12_000),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new QueueLessError("QueueLess could not reach the server. Try again in a moment.");
  }

  const isJSON = (response.headers.get("content-type") ?? "").includes("application/json");
  const data = isJSON ? await response.json().catch(() => null) : null;
  if (!response.ok) {
    throw new QueueLessError(data?.error?.message ?? "QueueLess could not complete this request.", response.status, data?.error?.code);
  }
  if (!data || typeof data !== "object") {
    throw new QueueLessError("The service returned an unreadable response.", response.status, "bad_response");
  }
  return data;
}

function cached(path, options) {
  const existing = cache.get(path);
  if (existing && existing.expires > Date.now()) return existing.promise;
  if (cache.size >= 80) cache.delete(cache.keys().next().value);
  const promise = request(path, options);
  cache.set(path, { expires: Date.now() + CACHE_MS, promise });
  promise.catch(() => {
    if (cache.get(path)?.promise === promise) cache.delete(path);
  });
  return promise;
}

export const api = {
  venues: () => cached("/venues"),
  dashboard: () => cached("/dashboard"),
  sources: (venue) => cached(`/sources?${new URLSearchParams({ venue_id: venue })}`),
  forecast(venue, start, end) {
    const query = new URLSearchParams({ start, end });
    return cached(`/venues/${encodeURIComponent(venue)}/forecast?${query}`);
  },
  quiet(venue, start, end) {
    const query = new URLSearchParams({ start, end });
    return cached(`/venues/${encodeURIComponent(venue)}/quiet-windows?${query}`);
  },
  recommend: (body, signal) => request("/visits/recommend", { body, signal }),
  checkIn: (venue, body, signal) => request(`/venues/${encodeURIComponent(venue)}/check-ins`, { body, signal }),
  community: (venue) => request(`/check-ins?${new URLSearchParams({ venue_id: venue })}`),
  sourceSettings: () => request("/sources"),
  updateSource: (source, body, token) => request(`/sources/${encodeURIComponent(source)}`, { body, token, method: "PATCH" }),
  resetDemo: (token) => request("/demo/reset", { token, method: "POST" }),
  reporter: () => request("/reporters/me"),
  simulate: (body, signal) => request("/simulations", { body, signal }),
  bookings: (date, token) => request(`/bookings?${new URLSearchParams({ date })}`, { token }),
  book: (body, token) => request("/bookings", { body, token }),
  cancelBooking: (id, token) => request(`/bookings/${encodeURIComponent(id)}`, { method: "DELETE", token }),
  redistribute: (body) => request("/redistribute", { body }),
  analytics: () => request("/analytics"),
  notifications(query) {
    return request(`/notifications?${query}`);
  },
  refresh: () => cache.clear(),
};
