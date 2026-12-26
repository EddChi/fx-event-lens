import { useEffect } from "react";

/** Name the browser tab after the page, so several open tabs can be told apart. */
export function usePageTitle(name: string): void {
  useEffect(() => {
    document.title = `${name} | FX Event Lens`;
  }, [name]);
}
