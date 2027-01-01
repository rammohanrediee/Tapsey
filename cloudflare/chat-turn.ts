export type ChatContextPrefetch = "missing" | "pending" | "settled";

/** True when this send uploaded a résumé after the connect-time context load started. */
export function chatContextRefreshRequested(body: unknown): boolean {
  if (body === null || typeof body !== "object") return false;
  return (body as { refreshContext?: unknown }).refreshContext === true;
}

/**
 * The connect handler starts context loading without blocking the WebSocket
 * upgrade. Reuse that load only while it is still in flight. A finished load
 * can miss a résumé or memory saved after it ran, so a later turn fetches again.
 */
export function shouldReusePrefetchedChatContext(
  prefetch: ChatContextPrefetch,
  refresh: boolean,
): boolean {
  return prefetch === "pending" && !refresh;
}

/** First HTTPS URL in a chat message, with trailing punctuation removed. */
export function extractBoardUrlCandidate(text: string): string | null {
  const matches = text.match(/https:\/\/[^\s<>"'`]+/gi) ?? [];
  for (const raw of matches) {
    const cleaned = raw.replace(/[),.;]+$/g, "");
    try {
      const url = new URL(cleaned);
      if (url.protocol === "https:") return cleaned;
    } catch {
      // Ignore malformed URL fragments and keep looking.
    }
  }
  return null;
}

/**
 * A short chat request whose job is to follow a company board URL.
 * Mixed job-search messages stay on the normal tool path.
 */
export function isBoardWatchRequest(text: string): boolean {
  const url = extractBoardUrlCandidate(text);
  if (!url) return false;
  const remainder = text.replace(url, " ").replace(/\s+/g, " ").trim();
  if (!remainder) return true;
  if (remainder.length > 120) return false;
  if (/\b(find|search|show|list|recommend)\b.{0,100}\b(jobs?|roles?|openings?|positions?)\b/i.test(remainder)) {
    return false;
  }
  return /\b(watch|add|follow|track|monitor)\b/i.test(remainder);
}

export function loadTurnContext<T>(options: {
  prefetch: Promise<T> | undefined;
  prefetchState: ChatContextPrefetch;
  refresh: boolean;
  load: () => Promise<T>;
}): Promise<T> {
  if (
    options.prefetch &&
    shouldReusePrefetchedChatContext(options.prefetchState, options.refresh)
  ) {
    return options.prefetch;
  }
  return options.load();
}
