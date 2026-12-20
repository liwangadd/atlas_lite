import { createContext, useContext } from "react";
import { UserRead } from "../api/types";

export interface AuthContextValue {
  user: UserRead | null;
  loading: boolean;
  canEdit: boolean;
  isAdmin: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

export const AuthContext = createContext<AuthContextValue>({
  user: null,
  loading: true,
  canEdit: false,
  isAdmin: false,
  login: async () => undefined,
  logout: () => undefined,
});

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}
