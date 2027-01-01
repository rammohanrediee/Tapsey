import assert from "node:assert/strict";
import { test } from "node:test";

import {
  chatContextRefreshRequested,
  extractBoardUrlCandidate,
  isBoardWatchRequest,
  loadTurnContext,
  shouldReusePrefetchedChatContext,
} from "./chat-turn.ts";

function delayed<T>(value: T, ms: number, onStart?: () => void): Promise<T> {
  return new Promise((resolve) => {
    onStart?.();
    setTimeout(() => resolve(value), ms);
  });
}

test("an in-flight context load is the turn context", async () => {
  const delayMs = 80;
  let fetches = 0;
  const load = () => {
    fetches += 1;
    return delayed("context", delayMs);
  };
  const prefetch = load();
  const started = performance.now();
  const value = await loadTurnContext({
    prefetch,
    prefetchState: "pending",
    refresh: false,
    load,
  });
  const elapsed = performance.now() - started;
  assert.equal(value, "context");
  assert.equal(fetches, 1);
  assert.ok(elapsed < delayMs + 40, `reuse took ${elapsed}ms`);
});

test("a second container wait is what the old serial path costs", async () => {
  const delayMs = 80;
  const started = performance.now();
  await delayed(undefined, delayMs);
  await delayed("context", delayMs);
  const elapsed = performance.now() - started;
  assert.ok(elapsed >= delayMs * 2 - 20, `serial path took ${elapsed}ms`);
});

test("a finished prefetch is not reused for a later turn", async () => {
  let fetches = 0;
  const load = () => {
    fetches += 1;
    return Promise.resolve(fetches === 1 ? "first" : "second");
  };
  const prefetch = load();
  await prefetch;
  const value = await loadTurnContext({
    prefetch,
    prefetchState: "settled",
    refresh: false,
    load,
  });
  assert.equal(value, "second");
  assert.equal(fetches, 2);
  assert.equal(shouldReusePrefetchedChatContext("settled", false), false);
  assert.equal(shouldReusePrefetchedChatContext("missing", false), false);
});

test("a résumé upload does not reuse context loaded before the file is saved", async () => {
  const value = await loadTurnContext({
    prefetch: Promise.resolve("before-upload"),
    prefetchState: "pending",
    refresh: true,
    load: () => Promise.resolve("after-upload"),
  });
  assert.equal(value, "after-upload");
  assert.equal(chatContextRefreshRequested({ refreshContext: true }), true);
  assert.equal(chatContextRefreshRequested({ refreshContext: false }), false);
  assert.equal(chatContextRefreshRequested({}), false);
  assert.equal(chatContextRefreshRequested(null), false);
  assert.equal(shouldReusePrefetchedChatContext("pending", true), false);
});

test("a pasted company board URL is a watch request", () => {
  assert.equal(
    extractBoardUrlCandidate("Watch https://jobs.ashbyhq.com/linear."),
    "https://jobs.ashbyhq.com/linear",
  );
  assert.equal(isBoardWatchRequest("https://jobs.lever.co/acme"), true);
  assert.equal(isBoardWatchRequest("Please follow https://job-boards.greenhouse.io/discord"), true);
  assert.equal(
    isBoardWatchRequest("Find jobs at https://jobs.ashbyhq.com/linear"),
    false,
  );
  assert.equal(isBoardWatchRequest("Find remote Python roles"), false);
});
