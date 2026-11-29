"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

type Resume = { id: string; original_filename: string; status: string };
type TalCV = {
  id: string; resume_id: string; version: number;
  content: {
    source_blocks: { id: string; text: string }[];
    reviewed_evidence: { id: string; text: string; source_quote: string }[];
  };
};
type Requirement = { requirement: string; state: string; job_quote: string | null; source_quote: string | null };
type Report = {
  archetype: string;
  score: number | null;
  score_basis: string;
  requirements: Requirement[];
  unknowns: string[];
  legitimacy: { signal: string; verified_employer: boolean };
};
type Draft = { sections: { evidence_id?: string; type: string; text: string; source_quote?: string }[]; diff: string };
type Evaluation = {
  id: string; resume_id: string; title: string; company_name: string; status: string;
  error_message: string | null; report: Report | null; cv_draft: Draft | null;
  approved_at: string | null;
};

const base = "/backend/api/v1";

async function readError(response: Response): Promise<string> {
  const data = await response.json().catch(() => null) as { detail?: string } | null;
  return data?.detail ?? `Request failed (${response.status})`;
}

export default function EvaluationWorkspace() {
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [cvs, setCvs] = useState<TalCV[]>([]);
  const [items, setItems] = useState<Evaluation[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestRef = useRef<{ payload: string; key: string } | null>(null);

  const refresh = useCallback(async () => {
    const [resumeResponse, cvResponse, evaluationResponse] = await Promise.all([
      apiFetch(`${base}/resumes/`), apiFetch(`${base}/tal-cvs/`),
      apiFetch(`${base}/evaluations/`),
    ]);
    if (!resumeResponse.ok || !cvResponse.ok || !evaluationResponse.ok) throw new Error("Could not load your workspace.");
    const nextResumes = await resumeResponse.json() as Resume[];
    const nextCvs = await cvResponse.json() as TalCV[];
    const nextItems = await evaluationResponse.json() as Evaluation[];
    setResumes(nextResumes);
    setCvs(nextCvs);
    setResumeId((current) => current || nextResumes.find((item) => item.status === "ready")?.id || "");
    setItems(nextItems);
    setSelected((current) => current ?? new URLSearchParams(window.location.search).get("selected") ?? nextItems[0]?.id ?? null);
  }, []);

  useEffect(() => {
    const first = window.setTimeout(() => {
      void refresh().catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load."));
    }, 0);
    const timer = window.setInterval(() => {
      void refresh().catch(() => undefined);
    }, 5000);
    return () => { window.clearTimeout(first); window.clearInterval(timer); };
  }, [refresh]);

  const current = items.find((item) => item.id === selected);
  const currentCV = cvs.filter((cv) => cv.resume_id === resumeId)
    .sort((left, right) => right.version - left.version)[0];

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const payload = JSON.stringify({
        resume_id: resumeId, title, company_name: company,
        job_url: url || null, description: description || null,
      });
      if (requestRef.current?.payload !== payload) {
        requestRef.current = { payload, key: crypto.randomUUID() };
      }
      const response = await apiFetch(`${base}/evaluations/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": requestRef.current.key },
        body: payload,
      });
      if (!response.ok) throw new Error(await readError(response));
      const created = await response.json() as Evaluation;
      requestRef.current = null;
      setSelected(created.id);
      setTitle(""); setCompany(""); setUrl(""); setDescription("");
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not add job.");
    } finally {
      setBusy(false);
    }
  }

  async function action(path: string) {
    if (!current) return;
    setBusy(true); setError("");
    try {
      const response = await apiFetch(`${base}/evaluations/${current.id}/${path}`, { method: "POST" });
      if (!response.ok) throw new Error(await readError(response));
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  async function download() {
    if (!current) return;
    setError("");
    const response = await apiFetch(`${base}/evaluations/${current.id}/cv.pdf`);
    if (!response.ok) { setError(await readError(response)); return; }
    const objectUrl = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = objectUrl; link.download = "tailored-cv.pdf"; link.click();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }

  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-8 text-tal-ink sm:px-8 sm:py-12">
      <nav className="flex flex-wrap gap-5 text-sm font-semibold text-tal-secondary" aria-label="Workspace">
        <Link href="/">Home</Link><Link href="/proofs">Résumé evidence</Link>
        <Link href="/applications">Applications</Link>
      </nav>
      <h1 className="mt-8 text-3xl font-black tracking-tight sm:text-5xl">Job evaluations</h1>
      <p className="mt-3 max-w-2xl text-tal-secondary">Your Tapsey CV is saved separately from each job report. Ask Tapsey to optimize it when you are ready.</p>
      {error && <p role="alert" className="mt-5 rounded-lg bg-tal-red-soft p-4 text-tal-red">{error}</p>}
      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <section className="rounded-2xl border border-tal-border bg-white p-6">
          <h2 className="text-xl font-bold">Your Tapsey CV</h2>
          <p className="mt-2 text-sm text-tal-secondary">A reusable snapshot of your uploaded résumé and reviewed evidence.</p>
          {currentCV ? <div className="mt-4 space-y-3 text-sm">
            <p className="font-semibold">Version {currentCV.version} · {currentCV.content.source_blocks.length} source sections · {currentCV.content.reviewed_evidence.length} reviewed claims</p>
            <details className="rounded-lg border border-tal-border p-3"><summary className="cursor-pointer font-semibold">View saved Tapsey CV</summary>
              <div className="mt-3 space-y-2">{currentCV.content.source_blocks.map((block) => <p key={block.id} className="whitespace-pre-wrap">{block.text}</p>)}</div>
            </details>
          </div> : <p className="mt-4 text-sm text-tal-secondary">Upload a résumé to create your Tapsey CV.</p>}
          <div className="mt-7 border-t border-tal-border pt-6">
          <h2 className="text-xl font-bold">Add a job</h2>
          <form onSubmit={(event) => void submit(event)} className="mt-5 space-y-4">
            <label className="block text-sm font-semibold">Reviewed résumé
              <select className="mt-2 w-full rounded-lg border border-tal-border p-3" value={resumeId} onChange={(event) => setResumeId(event.target.value)} required>
                <option value="">Select a résumé</option>
                {resumes.filter((item) => item.status === "ready").map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}
              </select>
            </label>
            {resumes.length === 0 && <p className="text-sm"><Link href="/proofs" className="underline">Upload a résumé first</Link>.</p>}
            <label className="block text-sm font-semibold">Role title<input className="mt-2 w-full rounded-lg border border-tal-border p-3" value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={200} /></label>
            <label className="block text-sm font-semibold">Company<input className="mt-2 w-full rounded-lg border border-tal-border p-3" value={company} onChange={(event) => setCompany(event.target.value)} required maxLength={200} /></label>
            <label className="block text-sm font-semibold">Public job URL<input className="mt-2 w-full rounded-lg border border-tal-border p-3" type="url" value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://…" /></label>
            <label className="block text-sm font-semibold">Job description<textarea className="mt-2 min-h-36 w-full rounded-lg border border-tal-border p-3" value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Paste the description here, or add a URL above" maxLength={50000} /></label>
            <button disabled={busy || !resumeId || (!url && description.length < 80)} className="min-h-11 w-full rounded-lg bg-tal-ink px-5 font-semibold text-white disabled:opacity-50">{busy ? "Working…" : "Save and evaluate"}</button>
          </form>
          </div>
        </section>
        <section className="min-w-0">
          <h2 className="text-xl font-bold">Saved jobs</h2>
          <div className="mt-4 flex flex-wrap gap-2">
            {items.map((item) => <button type="button" key={item.id} onClick={() => setSelected(item.id)} aria-pressed={selected === item.id} className={`rounded-lg border px-3 py-2 text-sm ${selected === item.id ? "border-tal-ink bg-tal-ink text-white" : "border-tal-border bg-white"}`}>{item.title} · {item.company_name}</button>)}
            {items.length === 0 && <p className="text-tal-secondary">No jobs evaluated yet.</p>}
          </div>
          {current && <div className="mt-5 space-y-6 rounded-2xl border border-tal-border bg-white p-6">
            <div><h3 className="text-2xl font-bold">{current.title}</h3><p className="text-tal-secondary">{current.company_name} · {current.status.replaceAll("_", " ")}</p></div>
            {current.status === "awaiting_review" && <p>Review at least one résumé claim in <Link className="underline" href="/proofs">Résumé evidence</Link>, then retry.</p>}
            {current.error_message && <p role="alert" className="text-tal-red">{current.error_message}</p>}
            {(current.status === "awaiting_review" || current.status === "failed") && <button type="button" disabled={busy} className="rounded-lg border border-tal-border px-4 py-2" onClick={() => void action("retry")}>Retry evaluation</button>}
            {current.report && <div className="space-y-4">
              <div><p className="text-sm font-semibold text-tal-secondary">Report card · {current.report.archetype}</p><p className="mt-1 text-3xl font-black">{current.report.score === null ? "Insufficient recognized requirements" : `${current.report.score}/100`}</p><p className="text-xs text-tal-secondary">{current.report.score_basis}. This is not a hiring probability.</p></div>
              <div><h4 className="font-bold">Evidence and gaps</h4><ul className="mt-2 space-y-3">{current.report.requirements.map((requirement) => <li key={requirement.requirement} className="rounded-lg bg-slate-50 p-3 text-sm"><strong>{requirement.requirement}</strong> · {requirement.state}{requirement.job_quote && <p className="mt-1 text-tal-secondary">Job: “{requirement.job_quote}”</p>}{requirement.source_quote && <p className="mt-1 text-tal-secondary">Résumé: “{requirement.source_quote}”</p>}</li>)}</ul></div>
              <div><h4 className="font-bold">Unknowns</h4><ul className="list-disc pl-5 text-sm text-tal-secondary">{current.report.unknowns.map((item) => <li key={item}>{item}</li>)}</ul></div>
              <p className="text-sm text-tal-secondary">Posting signal: {current.report.legitimacy.signal}. Employer identity has not been verified.</p>
              {!current.cv_draft && <button type="button" disabled={busy} className="rounded-lg bg-tal-ink px-5 py-3 font-semibold text-white disabled:opacity-50" onClick={() => void action("optimize")}>Optimize my Tapsey CV for this job</button>}
            </div>}
            {current.cv_draft && <div className="border-t border-tal-border pt-5"><h4 className="text-xl font-bold">Tailored CV draft</h4><p className="mt-1 text-sm text-tal-secondary">{current.cv_draft.diff}</p><ul className="mt-4 space-y-3">{current.cv_draft.sections.map((section, index) => <li key={section.evidence_id ?? index} className="rounded-lg bg-slate-50 p-3 text-sm"><strong className="capitalize">{section.type}</strong><p className="whitespace-pre-wrap">{section.text}</p>{section.source_quote && <p className="mt-1 text-tal-secondary">Source: “{section.source_quote}”</p>}</li>)}</ul><div className="mt-5">{current.approved_at ? <button type="button" className="rounded-lg bg-tal-ink px-5 py-3 font-semibold text-white" onClick={() => void download()}>Download approved PDF</button> : <button type="button" disabled={busy} className="rounded-lg bg-tal-ink px-5 py-3 font-semibold text-white disabled:opacity-50" onClick={() => void action("approve")}>Approve and create PDF</button>}</div></div>}
          </div>}
        </section>
      </div>
    </main>
  );
}
