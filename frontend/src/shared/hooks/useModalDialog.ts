import { useLayoutEffect, useRef } from "react";

/** Close before React detaches the dialog so the browser restores the opener. */
export function useModalDialog() {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return ref;
}
