import axios, { AxiosRequestConfig } from "axios";

export const httpClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api/v1",
  timeout: 20000,
});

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
