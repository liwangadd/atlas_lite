import { get, post } from "./requestFactory";
import { TokenResponse, UserRead } from "./types";

export function loginApi(username: string, password: string): Promise<TokenResponse> {
  return post<TokenResponse>("/auth/login", { username, password });
}

export function fetchMe(): Promise<UserRead> {
  return get<UserRead>("/auth/me");
}
