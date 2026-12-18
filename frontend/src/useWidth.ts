import { useEffect, useRef, useState } from "react";

/** The pixel width of an element, kept up to date, so an SVG can be drawn 1:1 and its
 * text stays the same size at every screen width. Test browsers without ResizeObserver
 * get the fallback. */
export function useWidth<T extends HTMLElement>(fallback = 600) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}
