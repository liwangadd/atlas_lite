import { createContext, useContext } from "react";
import { AccessMeRead } from "../api/types";

export interface AccessContextValue {
  access: AccessMeRead | null;
  loading: boolean;
  canEdit: boolean;
  isAdmin: boolean;
}

export const AccessContext = createContext<AccessContextValue>({
  access: null,
  loading: true,
  canEdit: false,
  isAdmin: false,
});

export function useAccess(): AccessContextValue {
  return useContext(AccessContext);
}
