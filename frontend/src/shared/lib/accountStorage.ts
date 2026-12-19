type Transfer = "resume" | "compose" | "login";

export function settingsKey(owner: string | null) {
  return owner ? `foresight.user.settings.account.${encodeURIComponent(owner)}` : "foresight.user.settings.guest";
}

function prefix(owner: string | null) {
  return `foresight.transfer.${owner ? encodeURIComponent(owner) : "guest"}:`;
}

export function transferStorageError(error: unknown, ko: boolean): string {
  if (!(error instanceof DOMException)) throw error;
  if (error.name === "QuotaExceededError") {
    return ko ? "브라우저 저장 공간이 부족합니다. 내용을 복사한 뒤 공간을 확보해 주세요."
      : "Browser storage is full. Copy your work before freeing up space.";
  }
  if (error.name === "SecurityError") {
    return ko ? "브라우저 저장소를 허용한 뒤 다시 시도해 주세요." : "Allow browser storage and try again.";
  }
  throw error;
}

export function storeTransfer(kind: Transfer, owner: string | null, payload: unknown) {
  const id = crypto.randomUUID();
  sessionStorage.setItem(`${prefix(owner)}${kind}:${id}`, JSON.stringify(payload));
  return id;
}

// Only guest sign-in callbacks can cross a session boundary. The first account
// to open one claims it; a later account cannot replay the same history entry.
export function loadTransfer(kind: Transfer, owner: string | null, id: string) {
  const suffix = `${kind}:${id}`;
  const key = prefix(owner) + suffix;
  const pending = prefix(null) + suffix;
  const raw = sessionStorage.getItem(key);
  if (raw !== null) {
    if (kind !== "resume") sessionStorage.removeItem(key);
    return raw;
  }
  if (!owner || kind === "compose") return null;
  const guest = sessionStorage.getItem(pending);
  if (guest !== null) {
    if (kind === "resume") sessionStorage.setItem(key, guest);
    sessionStorage.removeItem(pending);
  }
  return guest;
}

export function clearTransfers(owner: string) {
  const start = prefix(owner);
  try {
    for (let i = sessionStorage.length - 1; i >= 0; i--) {
      const key = sessionStorage.key(i);
      if (key?.startsWith(start)) sessionStorage.removeItem(key);
    }
  } catch {
    // Browser storage restrictions must not prevent sign-out.
  }
}
