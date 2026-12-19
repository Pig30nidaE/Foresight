// React ref for the selected move. Scroll only its list, not the page or editor.
export function observeCurrentMove(button: HTMLButtonElement | null) {
  if (!button?.parentElement) return;
  const list = button.parentElement;
  const observer = new ResizeObserver(() => {
    const visible = list.getBoundingClientRect();
    const target = button.getBoundingClientRect();
    if (target.top < visible.top) list.scrollTop += target.top - visible.top;
    else if (target.bottom > visible.bottom) list.scrollTop += target.bottom - visible.bottom;
  });
  observer.observe(list);
  return () => observer.disconnect();
}
