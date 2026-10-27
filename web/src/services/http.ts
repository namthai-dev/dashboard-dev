import { getAccessToken } from "../lib/sessionToken";

const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
  auth?: "required" | "none";
  signal?: AbortSignal;
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: () => void): () => void {
  unauthorizedHandler = handler;

  return () => {
    if (unauthorizedHandler === handler) {
      unauthorizedHandler = null;
    }
  };
}

interface ValidationIssue {
  msg?: unknown;
}

function describeDetail(detail: unknown): string | null {
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue: ValidationIssue) =>
        typeof issue.msg === "string" ? issue.msg : null,
      )
      .filter((message): message is string => message !== null);

    return messages.length > 0 ? messages.join("; ") : null;
  }

  return null;
}

async function readErrorMessage(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as {
    detail?: unknown;
  } | null;

  return (
    describeDetail(body?.detail) ??
    `Request failed with status ${response.status}`
  );
}

async function send(
  path: string,
  options: RequestOptions = {},
): Promise<Response> {
  const { method = "GET", json, form, auth = "required", signal } = options;
  const headers: Record<string, string> = {};

  if (auth === "required") {
    const token = getAccessToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  let body: BodyInit | undefined;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    body = form;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body,
      signal,
    });
  } catch (cause) {
    if (cause instanceof TypeError) {
      throw new ApiError(
        0,
        "Cannot reach the server. Check your connection and try again.",
      );
    }
    throw cause;
  }

  if (!response.ok) {
    const message = await readErrorMessage(response);
    if (response.status === 401 && auth === "required") {
      unauthorizedHandler?.();
    }
    throw new ApiError(response.status, message);
  }

  return response;
}

export async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const response = await send(path, options);

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export async function requestBlob(path: string): Promise<Blob> {
  const response = await send(path);

  return response.blob();
}
