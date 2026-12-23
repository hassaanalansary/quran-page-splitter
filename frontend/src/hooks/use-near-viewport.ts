import { useEffect, useState, type RefObject } from "react";

/**
 * Whether `ref`'s element has come within `margin` of the screen — and stays true
 * from then on, so what it starts (a request, a mount) happens once. True at once
 * where IntersectionObserver is missing.
 */
export function useNearViewport(ref: RefObject<Element | null>, margin = "600px"): boolean {
  const [near, setNear] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const element = ref.current;
    if (near || !element) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setNear(true);
      },
      { rootMargin: margin },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, margin, near]);
  return near;
}
