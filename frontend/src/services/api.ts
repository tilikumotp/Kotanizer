import type {
  Analysis,
  BrowseFoldersResponse,
  DryRunPlan,
  LibraryResponse,
  ParseResponse,
  PlanOperation,
  ReindexResponse,
  SearchMode,
  SearchResponse,
  TransactionBatch,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(payload.detail ?? `İstek başarısız (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  scan: (root_folder: string) =>
    request<ParseResponse[]>("/api/scan", {
      method: "POST",
      body: JSON.stringify({ root_folder, recursive: true }),
    }),
  analyze: (root_folder: string) =>
    request<Analysis>("/api/analyze", {
      method: "POST",
      body: JSON.stringify({ root_folder, recursive: true }),
    }),
  browseFolders: (path?: string) => {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return request<BrowseFoldersResponse>(`/api/folders${query}`);
  },
  pickFolder: async (): Promise<{ path: string }> => {
    if (typeof window !== "undefined") {
      const pywebview = (window as unknown as { pywebview?: { api?: { pick_folder?: () => Promise<string> } } }).pywebview;
      if (typeof pywebview?.api?.pick_folder === "function") {
        try {
          const path = await pywebview.api.pick_folder();
          return { path: path || "" };
        } catch (bridgeErr) {
          console.warn("pywebview native pick_folder failed, falling back to HTTP API:", bridgeErr);
        }
      }
    }
    return request<{ path: string }>("/api/pick-folder", { method: "POST" });
  },
  plan: (root_folder: string, operations: PlanOperation[]) =>
    request<DryRunPlan>("/api/transactions/plan", {
      method: "POST",
      body: JSON.stringify({ root_folder, operation_type: "organize", operations }),
    }),
  execute: (batch_id: string, excluded_paths: string[] = []) =>
    request<{ batch_id: string; status: string }>("/api/transactions/execute", {
      method: "POST",
      body: JSON.stringify({ batch_id, excluded_paths }),
    }),
  convert: (source_paths: string[], target_format: string) =>
    request<{ converted_paths: string[] }>("/api/convert", {
      method: "POST",
      body: JSON.stringify({ source_paths, target_format }),
    }),
  compile: (source_paths: string[], output_path: string, title: string) =>
    request<{ output_path: string }>("/api/compile", {
      method: "POST",
      body: JSON.stringify({ source_paths, output_path, title }),
    }),
  history: () => request<TransactionBatch[]>("/api/transactions"),
  searchLibrary: (q: string, mode: SearchMode = "hybrid", limit = 20) => {
    const query = `?q=${encodeURIComponent(q)}&mode=${encodeURIComponent(mode)}&limit=${limit}`;
    return request<SearchResponse>(`/api/search${query}`);
  },
  library: () => request<LibraryResponse>("/api/library"),
  reindexLibrary: () =>
    request<ReindexResponse>("/api/library/reindex", { method: "POST" }),
  rollback: (batch_id: string) =>
    request<{ batch_id: string; status: string }>("/api/transactions/rollback", {
      method: "POST",
      body: JSON.stringify({ batch_id }),
    }),
  openFile: (path: string, reveal_in_folder = false) =>
    request<{ status: string; path: string }>("/api/open-file", {
      method: "POST",
      body: JSON.stringify({ path, reveal_in_folder }),
    }),
  getRawFileUrl: (path: string) =>
    `${API_BASE}/api/raw-file?path=${encodeURIComponent(path)}`,
  progressStatus: () => request<ProgressMessage>("/api/progress"),
  confirm: async (message: string, title = "Kotanizer"): Promise<boolean> => {
    type ConfirmBridge = { pywebview?: { api?: { confirm?: (message: string, title: string) => Promise<boolean> } } };
    const bridge = (window as unknown as ConfirmBridge).pywebview?.api;
    if (typeof bridge?.confirm === "function") {
      try {
        return await bridge.confirm(message, title);
      } catch (bridgeError) {
        console.warn("pywebview native confirm failed, falling back to window.confirm:", bridgeError);
      }
    }
    return window.confirm(message);
  },
};

export type ProgressMessage = Record<string, unknown>;

export interface ProgressConnection {
  close(): void;
}

function resolveProgressUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.port === "5173" ? "127.0.0.1:8765" : window.location.host;
  return `${protocol}//${host}/ws/progress`;
}

/**
 * Live progress socket with automatic reconnect and initial-state replay.
 *
 * The socket is treated as disposable: if it drops mid-operation, clients keep working
 * (the HTTP calls still resolve) and the socket re-joins with exponential backoff, then
 * asks `GET /api/progress` for the current activity so a late subscriber is not blind.
 */
export function connectProgress(
  onMessage: (message: ProgressMessage) => void,
  options: { replay?: boolean } = {},
): ProgressConnection {
  const { replay = true } = options;
  let socket: WebSocket | null = null;
  let attempts = 0;
  let closed = false;
  let retryTimer: number | undefined;

  const scheduleReconnect = () => {
    if (closed) return;
    const delay = Math.min(10_000, 500 * 2 ** attempts);
    attempts += 1;
    retryTimer = window.setTimeout(connect, delay);
  };

  const connect = () => {
    if (closed) return;
    socket = new WebSocket(resolveProgressUrl());
    socket.addEventListener("open", () => {
      attempts = 0;
      if (!replay) return;
      api.progressStatus().then((status) => {
        if (status && typeof status.type === "string") onMessage(status);
      }).catch(() => {
        // The progress endpoint is best-effort convenience, never an error source.
      });
    });
    socket.addEventListener("message", (event) => {
      try {
        onMessage(JSON.parse(event.data) as ProgressMessage);
      } catch {
        onMessage({ type: "socket_error", message: "Gerçek zamanlı durum iletisi çözümlenemedi." });
      }
    });
    socket.addEventListener("close", () => {
      socket = null;
      scheduleReconnect();
    });
    socket.addEventListener("error", () => {
      // `close` always follows an error; the retry logic lives there.
    });
  };

  connect();
  return {
    close: () => {
      closed = true;
      if (retryTimer !== undefined) window.clearTimeout(retryTimer);
      socket?.close();
      socket = null;
    },
  };
}
