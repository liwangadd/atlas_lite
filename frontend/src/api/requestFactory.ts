import axios, { AxiosRequestConfig } from "axios";

const TOKEN_KEY = "atlas_access_token";

export function getStoredToken(): string | null {
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export const httpClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api/v1",
  timeout: 20000,
});

httpClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

httpClient.interceptors.response.use(
  (resp) => resp,
  (err) => {
    if (err.response?.status === 401 && !window.location.pathname.startsWith("/login")) {
      setStoredToken(null);
      window.location.href = "/login";
    }
    return Promise.reject(err);
  },
);

export async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const resp = await httpClient.get<T>(url, config);
  return resp.data;
}

export async function post<T>(
  url: string,
  data?: unknown,
  config?: AxiosRequestConfig,
): Promise<T> {
  const resp = await httpClient.post<T>(url, data, config);
  return resp.data;
}

export async function put<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const resp = await httpClient.put<T>(url, data, config);
  return resp.data;
}

export async function del<T = void>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const resp = await httpClient.delete<T>(url, config);
  return resp.data;
}
