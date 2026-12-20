import { useEffect, useRef } from "react";

export function useFirstScreenLoading(loading: boolean, hasData: boolean): boolean {
  const settledRef = useRef(false);
  useEffect(() => {
    if (!loading && hasData) {
      settledRef.current = true;
    }
  }, [loading, hasData]);
  if (settledRef.current) return false;
  return loading && !hasData;
}
