export interface DatabaseHealth {
  status: "connected" | "unavailable";
  available: boolean;
  dialect: string;
}

export interface BackendHealthResponse {
  status: "ok" | "degraded";
  service: string;
  project_name: string;
  version: string;
  architecture_version: string;
  database: DatabaseHealth;
}

export interface HealthCheckResult {
  backendOk: boolean;
  postgresOk: boolean;
  backendLabel: string;
  postgresLabel: string;
  version: string;
  architectureVersion: string;
  checkedAt: string;
  errorDetail: string | null;
}

export async function fetchSystemHealth(): Promise<HealthCheckResult> {
  const checkedAt = new Date().toLocaleTimeString("ru-RU");
  try {
    const response = await fetch("/health", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("json") ? await response.json() : null;

    if (response.ok && payload) {
      const data = payload as BackendHealthResponse;
      const pgOk = Boolean(data.database?.available && data.database?.status === "connected");
      return {
        backendOk: data.status === "ok",
        postgresOk: pgOk,
        backendLabel: data.status === "ok" ? "Доступен (HTTP 200)" : "Деградация",
        postgresLabel: pgOk ? "Подключён (PostgreSQL 16)" : "Недоступен",
        version: data.version || "M0",
        architectureVersion: data.architecture_version || "1.2.1",
        checkedAt,
        errorDetail: null,
      };
    }

    const detail =
      payload?.detail || `Backend ответил со статусом HTTP ${response.status}`;
    const pgUnavailable = response.status === 503;

    return {
      backendOk: pgUnavailable,
      postgresOk: false,
      backendLabel: pgUnavailable
        ? "Запущен (HTTP 503 — БД недоступна)"
        : `Ошибка (HTTP ${response.status})`,
      postgresLabel: "Недоступен",
      version: payload?.details?.version || "M0",
      architectureVersion: "1.2.1",
      checkedAt,
      errorDetail: detail,
    };
  } catch (err) {
    return {
      backendOk: false,
      postgresOk: false,
      backendLabel: "Недоступен",
      postgresLabel: "Нет данных (Backend недоступен)",
      version: "M0",
      architectureVersion: "1.2.1",
      checkedAt,
      errorDetail: err instanceof Error ? err.message : "Сетевая ошибка",
    };
  }
}
