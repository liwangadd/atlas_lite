import { ReactNode, useEffect, useMemo, useState } from "react";
import { fetchAccessMe } from "../api/access";
import { AccessMeRead } from "../api/types";
import { AccessContext } from "./accessContextValue";

interface AccessProviderProps {
  children: ReactNode;
}

export function AccessProvider({ children }: AccessProviderProps) {
  const [access, setAccess] = useState<AccessMeRead | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchAccessMe()
      .then((res) => setAccess(res))
      .catch(() => setAccess(null))
      .finally(() => setLoading(false));
  }, []);

  const value = useMemo(
    () => ({
      access,
      loading,
      canEdit: access?.role === "admin" || access?.role === "meta_mgr",
      isAdmin: access?.role === "admin",
    }),
    [access, loading],
  );

  return <AccessContext.Provider value={value}>{children}</AccessContext.Provider>;
}
