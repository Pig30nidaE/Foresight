"use client";

import { useEffect, useState } from "react";

/** Recheck wall time on resume and split delays longer than a browser timer. */
export function useBeforeDeadline(deadline: number) {
  const [expiredThrough, setExpiredThrough] = useState(() => Date.now());
  const pending = Number.isFinite(deadline) && deadline > expiredThrough;
  useEffect(() => {
    if (!pending) return;
    let timer: number;
    const schedule = () => {
      window.clearTimeout(timer);
      const remaining = deadline - Date.now();
      if (remaining <= 0) setExpiredThrough(deadline);
      else timer = window.setTimeout(schedule, Math.min(remaining, 2_147_483_647));
    };
    schedule();
    document.addEventListener("visibilitychange", schedule);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [deadline, pending]);
  return pending;
}
