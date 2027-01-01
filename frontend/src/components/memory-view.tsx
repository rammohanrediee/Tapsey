"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type Category = "preference" | "skill" | "goal" | "constraint";
type Memory = {
  id: string;
  text: string;
  category: Category;
  status: "pending" | "approved";
  replaces_id: string | null;
  source_conversation_id: string | null;
};

const categories: Category[] = ["preference", "skill", "goal", "constraint"];

async function readMemories(status: "pending" | "approved", conversationId?: string): Promise<Memory[]> {
  const query = new URLSearchParams({ status });
  if (conversationId) query.set("conversation_id", conversationId);
  const response = await apiFetch(`/backend/api/v1/memories?${query}`);
  if (!response.ok) throw new Error(`Could not load memories (${response.status}).`);
  return response.json() as Promise<Memory[]>;
}

export default function MemoryView({ conversationId }: { conversationId?: string }) {
  const [pending, setPending] = useState<Memory[]>([]);
  const [approved, setApproved] = useState<Memory[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [category, setCategory] = useState<Category>("preference");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    const [nextPending, nextApproved] = await Promise.all([
      readMemories("pending", conversationId),
      readMemories("approved"),
    ]);
    setPending(nextPending);
    setApproved(nextApproved);
    setError("");
  }, [conversationId]);

  useEffect(() => {
    let active = true;
    const load = () => { void refresh().catch(() => { if (active) setError("Could not load memory. Try again."); }); };
    load();
    const timer = conversationId ? window.setInterval(load, 5000) : null;
    return () => { active = false; if (timer !== null) window.clearInterval(timer); };
  }, [conversationId, refresh]);

  async function change(memory: Memory, action: "approve" | "save" | "delete") {
    setBusy(memory.id);
    setError("");
    try {
      const path = `/backend/api/v1/memories/${memory.id}`;
      const response = action === "delete"
        ? await apiFetch(path, { method: "DELETE" })
        : await apiFetch(action === "approve" ? `${path}/approve` : path, {
          method: action === "approve" ? "POST" : "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: editing === memory.id ? draft.trim() : memory.text, category: editing === memory.id ? category : memory.category }),
        });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({})) as { detail?: string };
        throw new Error(detail.detail ?? `Memory request failed (${response.status}).`);
      }
      setEditing(null);
      await refresh();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not update memory.");
    } finally {
      setBusy(null);
    }
  }

  function beginEdit(memory: Memory) {
    setEditing(memory.id);
    setDraft(memory.text);
    setCategory(memory.category);
  }

  const compact = Boolean(conversationId);
  if (compact && pending.length === 0 && !error) return null;
  return (
    <section className={compact ? "mx-4 mb-3 rounded-xl border border-tal-border bg-tal-subtle p-4" : "mx-auto w-full max-w-3xl px-4 py-8 sm:px-8"} aria-label="Career memory">
      <div className="flex items-center justify-between gap-3">
        <div>
          {compact ? <h2 className="font-semibold text-tal-ink">Remember for future chats?</h2> : <h1 className="text-2xl font-semibold tracking-tight text-tal-ink">Memory</h1>}
          {!compact && <p className="mt-2 text-sm leading-6 text-tal-secondary">Only facts you approve can be used in future chats. These do not count as verified résumé evidence.</p>}
        </div>
        {!compact && <button type="button" onClick={() => void refresh().catch(() => setError("Could not load memory."))} className="text-sm underline">Refresh</button>}
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-tal-red">{error}</p>}
      {!compact && <h3 className="mt-8 text-sm font-semibold text-tal-secondary">Suggestions</h3>}
      {pending.length === 0 && !compact && <p className="mt-2 text-sm text-tal-muted">No suggestions waiting for review.</p>}
      {pending.map((memory) => (
        <div key={memory.id} className="mt-3 rounded-xl border border-tal-border bg-tal-surface p-4">
          <p className="text-xs font-semibold uppercase text-tal-muted">{memory.category}{memory.replaces_id ? " · replaces an earlier memory" : ""}</p>
          {memory.replaces_id && <p className="mt-1 text-xs text-tal-muted">Current: {approved.find((item) => item.id === memory.replaces_id)?.text ?? "Earlier fact removed"}</p>}
          {editing === memory.id ? (
            <div className="mt-2 space-y-2">
              <input value={draft} maxLength={250} onChange={(event) => setDraft(event.target.value)} className="w-full rounded-lg border border-tal-border p-2 text-tal-ink" aria-label="Edit suggested memory" />
              <select value={category} onChange={(event) => setCategory(event.target.value as Category)} className="rounded-lg border border-tal-border p-2" aria-label="Memory category">{categories.map((item) => <option key={item} value={item}>{item}</option>)}</select>
            </div>
          ) : <p className="mt-2 text-sm text-tal-ink">{memory.text}</p>}
          <div className="mt-3 flex flex-wrap gap-2 text-sm">
            <button type="button" disabled={busy === memory.id || (editing === memory.id && !draft.trim())} onClick={() => void change(memory, "approve")} className="rounded-lg bg-tal-ink px-3 py-2 font-semibold text-tal-surface disabled:opacity-50">Approve</button>
            <button type="button" disabled={busy === memory.id} onClick={() => editing === memory.id ? setEditing(null) : beginEdit(memory)} className="rounded-lg border border-tal-border px-3 py-2">{editing === memory.id ? "Cancel edit" : "Edit"}</button>
            <button type="button" disabled={busy === memory.id} onClick={() => void change(memory, "delete")} className="rounded-lg border border-tal-border px-3 py-2">Dismiss</button>
          </div>
        </div>
      ))}
      {!compact && <>
        <h3 className="mt-8 text-sm font-semibold text-tal-secondary">Approved facts ({approved.length}/50)</h3>
        {approved.length === 0 && <p className="mt-2 text-sm text-tal-muted">Approve a suggestion during chat to start your profile.</p>}
        {approved.map((memory) => (
          <div key={memory.id} className="mt-3 rounded-xl border border-tal-border bg-tal-surface p-4">
            {editing === memory.id ? (
              <div className="space-y-2">
                <input value={draft} maxLength={250} onChange={(event) => setDraft(event.target.value)} className="w-full rounded-lg border border-tal-border p-2" aria-label="Edit approved memory" />
                <select value={category} onChange={(event) => setCategory(event.target.value as Category)} className="rounded-lg border border-tal-border p-2" aria-label="Memory category">{categories.map((item) => <option key={item} value={item}>{item}</option>)}</select>
              </div>
            ) : <><p className="text-xs font-semibold uppercase text-tal-muted">{memory.category}</p><p className="mt-2 text-sm text-tal-ink">{memory.text}</p></>}
            <div className="mt-3 flex gap-2 text-sm">
              <button type="button" disabled={busy === memory.id || (editing === memory.id && !draft.trim())} onClick={() => editing === memory.id ? void change(memory, "save") : beginEdit(memory)} className="rounded-lg border border-tal-border px-3 py-2">{editing === memory.id ? "Save" : "Edit"}</button>
              <button type="button" disabled={busy === memory.id} onClick={() => void change(memory, "delete")} className="rounded-lg border border-tal-border px-3 py-2">Delete</button>
            </div>
          </div>
        ))}
      </>}
    </section>
  );
}
