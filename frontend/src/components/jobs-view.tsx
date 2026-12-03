"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, RefreshCw, Search, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import styles from "./jobs-view.module.css";

type Board = { id: string; provider: string; company_name: string; board_url: string; last_scanned_at: string | null; last_error: string | null };
type Job = { id: string; company_name: string; provider: string; title: string; location: string | null; work_mode: string | null; employment_type: string | null; description: string | null; job_url: string; apply_url: string; last_verified_at: string; posted_at: string | null; first_seen_at: string };
type Scan = { board_id: string; status: string; found_count: number; error: string | null };
type Facets = Record<string, string[]>;
type SearchResponse = { jobs: Job[]; has_more: boolean; facets: Facets };
type Advanced = {
  titleTerms: string; excludeTitleTerms: string; descriptionTerms: string;
  excludeDescriptionTerms: string; locationExcludeTerms: string;
  skills: string; excludeSkills: string; requireAllSkills: boolean;
  roleCategory: string; seniority: string; experienceMax: string;
  region: string; city: string; employmentType: string; contractType: string;
  excludeCompany: string; source: string; salaryMin: string; salaryMax: string;
  salaryCurrency: string; salaryPeriod: string; visaSponsorship: string;
  relocation: string; englishLevel: string; postedWithinDays: string;
};
const EMPTY_ADVANCED: Advanced = {
  titleTerms: "", excludeTitleTerms: "", descriptionTerms: "", excludeDescriptionTerms: "",
  locationExcludeTerms: "", skills: "", excludeSkills: "", requireAllSkills: false,
  roleCategory: "", seniority: "", experienceMax: "", region: "", city: "",
  employmentType: "", contractType: "", excludeCompany: "", source: "",
  salaryMin: "", salaryMax: "", salaryCurrency: "", salaryPeriod: "",
  visaSponsorship: "", relocation: "", englishLevel: "", postedWithinDays: "",
};
const PAGE_SIZE = 50;

function terms(value: string) { return value.split(",").map((item) => item.trim()).filter(Boolean); }

async function jobsApi(path: string, init?: RequestInit) {
  const response = await apiFetch(`/backend/api/v1/jobs${path}`, init);
  if (!response.ok) {
    const data = await response.json().catch(() => ({})) as { detail?: string };
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return response.status === 204 ? null : response.json();
}

function dateLabel(value: string | null) {
  return value ? new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "Not scanned";
}

export default function JobsView() {
  const [boards, setBoards] = useState<Board[]>([]);
  const [catalog, setCatalog] = useState<Board[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [moreLoading, setMoreLoading] = useState(false);
  const [boardUrl, setBoardUrl] = useState("");
  const [query, setQuery] = useState("");
  const [location, setLocation] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [company, setCompany] = useState("");
  const [sinceDays, setSinceDays] = useState("");
  const [countries, setCountries] = useState("");
  const [facets, setFacets] = useState<Facets>({});
  const [advanced, setAdvanced] = useState<Advanced>(EMPTY_ADVANCED);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [scanResult, setScanResult] = useState("");

  const searchPayload = useCallback((offset = 0) => {
    return {
      query: query || null, locations: location ? [location] : [],
      work_modes: workMode ? [workMode] : [], companies: company ? [company] : [],
      new_within_days: sinceDays ? Number(sinceDays) : null,
      countries: terms(countries).map((country) => country.toUpperCase()).filter((country) => /^[A-Z]{2}$/.test(country)), title_terms: terms(advanced.titleTerms),
      exclude_title_terms: terms(advanced.excludeTitleTerms),
      description_terms: terms(advanced.descriptionTerms),
      exclude_description_terms: terms(advanced.excludeDescriptionTerms),
      location_exclude_terms: terms(advanced.locationExcludeTerms),
      skills: terms(advanced.skills), exclude_skills: terms(advanced.excludeSkills),
      require_all_skills: advanced.requireAllSkills,
      role_categories: advanced.roleCategory ? [advanced.roleCategory] : [],
      seniorities: advanced.seniority ? [advanced.seniority] : [],
      experience_max_years: advanced.experienceMax ? Number(advanced.experienceMax) : null,
      regions: advanced.region ? [advanced.region] : [], cities: advanced.city ? [advanced.city] : [],
      employment_types: advanced.employmentType ? [advanced.employmentType] : [],
      contract_types: advanced.contractType ? [advanced.contractType] : [],
      exclude_companies: terms(advanced.excludeCompany),
      sources: advanced.source ? [advanced.source] : [],
      salary_min: advanced.salaryMin ? Number(advanced.salaryMin) : null,
      salary_max: advanced.salaryMax ? Number(advanced.salaryMax) : null,
      salary_currency: advanced.salaryCurrency || null, salary_period: advanced.salaryPeriod || null,
      visa_sponsorship: advanced.visaSponsorship === "" ? null : advanced.visaSponsorship === "yes",
      relocation: advanced.relocation ? [advanced.relocation] : [],
      english_levels: advanced.englishLevel ? [advanced.englishLevel] : [],
      posted_within_days: advanced.postedWithinDays ? Number(advanced.postedWithinDays) : null,
      offset, limit: PAGE_SIZE,
    };
  }, [query, location, workMode, company, sinceDays, countries, advanced]);

  const searchPage = useCallback(async (offset = 0) => {
    return jobsApi("/search", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(searchPayload(offset)),
    }) as Promise<SearchResponse>;
  }, [searchPayload]);

  function updateAdvanced<K extends keyof Advanced>(key: K, value: Advanced[K]) {
    setAdvanced((current) => ({ ...current, [key]: value }));
  }

  const refresh = useCallback(async () => {
    try {
      const [nextBoards, nextCatalog, result] = await Promise.all([
        jobsApi("/boards") as Promise<Board[]>,
        jobsApi("/catalog") as Promise<Board[]>,
        searchPage(),
      ]);
      setBoards(nextBoards);
      setCatalog(nextCatalog);
      setJobs(result.jobs);
      setHasMore(result.has_more);
      setFacets(result.facets);
      setError("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load jobs.");
    } finally {
      setLoading(false);
    }
  }, [searchPage]);

  useEffect(() => { const timer = setTimeout(() => { void refresh(); }, 220); return () => clearTimeout(timer); }, [refresh]);

  async function loadMore() {
    setMoreLoading(true);
    try {
      const result = await searchPage(jobs.length);
      setJobs((current) => [...current, ...result.jobs]);
      setHasMore(result.has_more);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load more jobs.");
    } finally { setMoreLoading(false); }
  }

  async function addBoard(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setScanResult("");
    try {
      await jobsApi("/boards", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ board_url: boardUrl }) });
      setBoardUrl("");
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not add board.");
    } finally { setBusy(false); }
  }

  async function scan() {
    setBusy(true); setError(""); setScanResult("");
    try {
      const result = await jobsApi("/scan", { method: "POST" }) as Scan[];
      const success = result.filter((item) => item.status === "success");
      const failed = result.filter((item) => item.status === "failed");
      const skipped = result.filter((item) => item.status === "skipped");
      setScanResult(`${success.length} board${success.length === 1 ? "" : "s"} scanned · ${success.reduce((sum, item) => sum + item.found_count, 0)} jobs found${skipped.length ? ` · ${skipped.length} recently scanned` : ""}${failed.length ? ` · ${failed.length} failed` : ""}`);
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Scan failed.");
    } finally { setBusy(false); }
  }

  async function removeBoard(id: string) {
    setBusy(true); setError("");
    try {
      await jobsApi(`/boards/${id}`, { method: "DELETE" });
      await refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not remove board.");
    } finally { setBusy(false); }
  }

  return <div className={styles.page}>
    <header className={styles.header}>
      <div><h1>Live roles, ready to explore.</h1><p>Browse public openings from company career boards. Tapsey checks the shared feed daily.</p></div>
      {boards.length > 0 && <button type="button" onClick={() => void scan()} disabled={busy} className={styles.scanButton}><RefreshCw size={16} aria-hidden="true" />{busy ? "Working…" : "Refresh watched"}</button>}
    </header>
    <div className={styles.body}>
      {error && <p role="alert" className={styles.error}>{error}</p>}
      {scanResult && <p role="status" className={styles.success}>{scanResult}</p>}
      <section className={styles.watchPanel} aria-labelledby="watch-heading">
        <div className={styles.sectionTitle}><h2>Public sources</h2><span>{catalog.length}</span></div>
        <p className={styles.sourceIntro}>Open roles from these company boards appear for every signed-in user.</p>
        {catalog.length > 0 && <div className={styles.sourceList}>{catalog.map((board) => <a key={board.id} href={board.board_url} target="_blank" rel="noopener noreferrer">{board.company_name}<ArrowUpRight size={13} aria-hidden="true" /></a>)}</div>}
        <div className={styles.sectionTitle}><h2 id="watch-heading">Watch another board</h2><span>{boards.length}</span></div>
        <form onSubmit={(event) => void addBoard(event)} className={styles.addForm}>
          <label htmlFor="board-url">Company board URL</label>
          <div><input id="board-url" type="url" required placeholder="https://jobs.ashbyhq.com/company" value={boardUrl} onChange={(event) => setBoardUrl(event.target.value)} /><button type="submit" disabled={busy}>Add board</button></div>
          <p>Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, JazzHR, and Jobvite public company boards are supported. iCIMS and Workday need further validation.</p>
        </form>
        {loading ? <p className={styles.empty}>Loading boards…</p> : boards.length === 0 ? null : <ul className={styles.boardList}>{boards.map((board) => <li key={board.id}>
          <div><strong>{board.company_name}</strong><span>{board.provider} · {dateLabel(board.last_scanned_at)}</span>{board.last_error && <small role="status">Last scan failed: {board.last_error}</small>}</div>
          <button type="button" aria-label={`Stop watching ${board.company_name}`} title="Stop watching" onClick={() => void removeBoard(board.id)} disabled={busy}><X size={17} /></button>
        </li>)}</ul>}
      </section>
      <section className={styles.results} aria-labelledby="results-heading">
        <div className={styles.sectionTitle}><h2 id="results-heading">Open roles</h2><span>{jobs.length}</span></div>
        <div className={styles.filters}>
          <label><Search size={16} aria-hidden="true" /><span className={styles.srOnly}>Search roles</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Role or company" /></label>
          <label><span className={styles.srOnly}>Location</span><input value={location} onChange={(event) => setLocation(event.target.value)} placeholder="Location" /></label>
          <label><span className={styles.srOnly}>Hiring countries</span><input value={countries} onChange={(event) => setCountries(event.target.value)} placeholder="Hiring countries (US, IN...)" title="Comma-separated ISO country codes; unknown eligibility does not match" /></label>
          <label><span className={styles.srOnly}>Work mode</span><select value={workMode} onChange={(event) => setWorkMode(event.target.value)}><option value="">Any work mode</option><option value="Remote">Remote</option><option value="Hybrid">Hybrid</option><option value="Onsite">On-site</option></select></label>
          <label><span className={styles.srOnly}>Company</span><select value={company} onChange={(event) => setCompany(event.target.value)}><option value="">Any company</option>{[...new Map([...catalog, ...boards].map((board) => [board.id, board])).values()].map((board) => <option key={board.id} value={board.company_name}>{board.company_name}</option>)}</select></label>
          <label><span className={styles.srOnly}>Freshness</span><select value={sinceDays} onChange={(event) => setSinceDays(event.target.value)}><option value="">Any date</option><option value="7">New this week</option><option value="30">New this month</option></select></label>
        </div>
        <div className={styles.filterActions}>
          <details className={styles.advancedFilters}>
            <summary>Advanced filters</summary>
            <div className={styles.advancedGrid}>
              <label>Job type<select value={advanced.employmentType} onChange={(event) => updateAdvanced("employmentType", event.target.value)}><option value="">Any job type</option>{(facets.employment_types || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Contract arrangement<select value={advanced.contractType} onChange={(event) => updateAdvanced("contractType", event.target.value)}><option value="">Any arrangement</option>{(facets.contract_types || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Role family<select value={advanced.roleCategory} onChange={(event) => updateAdvanced("roleCategory", event.target.value)}><option value="">Any role family</option>{(facets.role_categories || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Seniority<select value={advanced.seniority} onChange={(event) => updateAdvanced("seniority", event.target.value)}><option value="">Any seniority</option>{(facets.seniorities || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>ATS source<select value={advanced.source} onChange={(event) => updateAdvanced("source", event.target.value)}><option value="">Any source</option>{(facets.sources || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Hiring region<select value={advanced.region} onChange={(event) => updateAdvanced("region", event.target.value)}><option value="">Any region</option>{(facets.regions || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Workplace city<input value={advanced.city} onChange={(event) => updateAdvanced("city", event.target.value)} placeholder="City" /></label>
              <label>Exclude companies<input value={advanced.excludeCompany} onChange={(event) => updateAdvanced("excludeCompany", event.target.value)} placeholder="Comma-separated names" /></label>
              <label>Title terms<input value={advanced.titleTerms} onChange={(event) => updateAdvanced("titleTerms", event.target.value)} placeholder="Any of these terms" /></label>
              <label>Exclude title terms<input value={advanced.excludeTitleTerms} onChange={(event) => updateAdvanced("excludeTitleTerms", event.target.value)} placeholder="Comma-separated terms" /></label>
              <label>Description terms<input value={advanced.descriptionTerms} onChange={(event) => updateAdvanced("descriptionTerms", event.target.value)} placeholder="Any of these terms" /></label>
              <label>Exclude description terms<input value={advanced.excludeDescriptionTerms} onChange={(event) => updateAdvanced("excludeDescriptionTerms", event.target.value)} placeholder="Comma-separated terms" /></label>
              <label>Exclude locations<input value={advanced.locationExcludeTerms} onChange={(event) => updateAdvanced("locationExcludeTerms", event.target.value)} placeholder="Comma-separated places" /></label>
              <label>Skills<input value={advanced.skills} onChange={(event) => updateAdvanced("skills", event.target.value)} placeholder="Comma-separated skills" /></label>
              <label>Exclude skills<input value={advanced.excludeSkills} onChange={(event) => updateAdvanced("excludeSkills", event.target.value)} placeholder="Comma-separated skills" /></label>
              <label className={styles.checkboxLabel}><input type="checkbox" checked={advanced.requireAllSkills} onChange={(event) => updateAdvanced("requireAllSkills", event.target.checked)} /> Require every listed skill</label>
              <label>Maximum required experience<input type="number" min="0" max="50" step="0.5" value={advanced.experienceMax} onChange={(event) => updateAdvanced("experienceMax", event.target.value)} placeholder="Years" /></label>
              <label>Minimum pay<input type="number" min="0" value={advanced.salaryMin} onChange={(event) => updateAdvanced("salaryMin", event.target.value)} placeholder="Amount" /></label>
              <label>Maximum pay<input type="number" min="0" value={advanced.salaryMax} onChange={(event) => updateAdvanced("salaryMax", event.target.value)} placeholder="Amount" /></label>
              <label>Pay currency<input value={advanced.salaryCurrency} onChange={(event) => updateAdvanced("salaryCurrency", event.target.value.toUpperCase())} maxLength={3} placeholder="USD" /></label>
              <label>Pay period<select value={advanced.salaryPeriod} onChange={(event) => updateAdvanced("salaryPeriod", event.target.value)}><option value="">Any period</option>{(facets.salary_periods || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Visa sponsorship<select value={advanced.visaSponsorship} onChange={(event) => updateAdvanced("visaSponsorship", event.target.value)}><option value="">Any</option><option value="yes">Offered</option><option value="no">Not offered</option></select></label>
              <label>Relocation<select value={advanced.relocation} onChange={(event) => updateAdvanced("relocation", event.target.value)}><option value="">Any</option>{(facets.relocation || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>English requirement<select value={advanced.englishLevel} onChange={(event) => updateAdvanced("englishLevel", event.target.value)}><option value="">Any</option>{(facets.english_levels || []).map((value) => <option key={value}>{value}</option>)}</select></label>
              <label>Posted within<input type="number" min="1" max="365" value={advanced.postedWithinDays} onChange={(event) => updateAdvanced("postedWithinDays", event.target.value)} placeholder="Days" /></label>
            </div>
          </details>
          <button type="button" onClick={() => { setQuery(""); setLocation(""); setCountries(""); setWorkMode(""); setCompany(""); setSinceDays(""); setAdvanced(EMPTY_ADVANCED); }}>Clear filters</button>
        </div>
        {facets.countries?.length > 0 && <p className={styles.filterHint}>Countries with explicit hiring data: {facets.countries.join(", ")}. Other postings have unknown eligibility.</p>}
        {loading ? <p className={styles.empty}>Loading jobs…</p> : jobs.length === 0 ? <p className={styles.empty}>No matching live jobs. Try a different search or check back after the next scan.</p> : <div className={styles.jobList}>{jobs.map((job) => <article key={job.id} className={styles.jobCard}>
          <div><p className={styles.company}>{job.company_name}</p><h3>{job.title}</h3><p className={styles.meta}>{[job.location, job.work_mode, job.employment_type].filter(Boolean).join(" · ") || "Location not listed"}</p><p className={styles.verified}>{job.posted_at ? `Posted ${dateLabel(job.posted_at)} · ` : ""}New to Tapsey {dateLabel(job.first_seen_at)} · Verified {dateLabel(job.last_verified_at)} · {job.provider}</p></div>
          <a href={job.apply_url} target="_blank" rel="noopener noreferrer" className={styles.openLink}>Open application <ArrowUpRight size={16} aria-hidden="true" /></a>
        </article>)}{hasMore && <button type="button" className={styles.moreButton} onClick={() => void loadMore()} disabled={moreLoading}>{moreLoading ? "Loading…" : "Load more roles"}</button>}</div>}
      </section>
    </div>
  </div>;
}
