import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./api";
import CloudSettings from "./CloudSettings";

type Subject = { id: string; name: string };
type DraftChapter = {
  chapter_id: string; number: number; title: string; page_start: number; page_end: number;
  status: string; sections: { heading: string; page_start: number; sample: string }[];
  include?: boolean; note?: string;
};
type Draft = {
  draft_id: string; chapters: DraftChapter[]; is_pdf: boolean; first_page: number; last_page: number;
  ocr_pages: number; detected: boolean; duplicate: boolean;
};

const SUBJECT_LANGUAGE: Record<string, string> = { hindi: "hi", malayalam: "ml", sanskrit: "sa" };

function errorText(e: unknown) {
  const text = e instanceof Error ? e.message : String(e);
  if (text === "Failed to fetch" || text === "NetworkError when attempting to fetch resource.") return "Could not reach the app. Check that it is running and try again.";
  if (text === "Internal Server Error") return "Something went wrong inside the app. Please try again.";
  if (text.startsWith('{"detail"')) return "Please check that every field is filled in correctly.";
  return text;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export default function Parent() {
  const [pin, setPin] = useState("");
  const [unlocked, setUnlocked] = useState(false);
  const [diag, setDiag] = useState<any>(null);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subject, setSubject] = useState("math");
  const [language, setLanguage] = useState("en");
  const [mode, setMode] = useState("auto");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [edited, setEdited] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<{ message: string; done: number; total: number } | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const previewRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (unlocked) api<Subject[]>("/api/subjects").then(setSubjects).catch((e) => setError(errorText(e)));
  }, [unlocked]);

  async function unlock(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/api/parent/unlock", { method: "POST", body: JSON.stringify({ pin }) });
      setUnlocked(true);
      api("/api/parent/diagnostics", {}, pin).then(setDiag).catch(() => undefined);
    } catch (err) {
      const text = errorText(err);
      setError(text === "Invalid PIN" ? "That PIN is not correct." : text);
    }
  }

  function show(next: Draft) {
    setDraft({ ...next, chapters: next.chapters.map((c) => ({ ...c, include: c.status === "preview" })) });
    setEdited(false);
    setTimeout(() => previewRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  }

  async function upload(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const file = fd.get("file");
    if (!(file instanceof File && file.name)) {
      fd.delete("file");
      if (!String(fd.get("pasted_text") || "").trim()) { setError("Choose a file or paste some notes first."); return; }
    }
    for (const key of ["page_start", "page_end"]) if (!fd.get(key)) fd.delete(key);
    fd.set("ocr", fd.get("ocr") ? "true" : "false");
    setBusy(true); setError(""); setMsg(""); setDraft(null);
    setProgress({ message: "Uploading…", done: 0, total: 0 });
    try {
      let job: any = await api("/api/parent/import", { method: "POST", body: fd }, pin);
      while (job.state === "running") {
        setProgress({ message: job.message, done: job.done, total: job.total });
        await sleep(1000);
        job = await api(`/api/parent/import/${job.job_id}`, {}, pin);
      }
      if (job.state === "error") throw new Error(job.error);
      show(job.result);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false); setProgress(null);
    }
  }

  function change(index: number, patch: Partial<DraftChapter>) {
    if (!draft) return;
    setDraft({ ...draft, chapters: draft.chapters.map((c, i) => (i === index ? { ...c, ...patch } : c)) });
    if (!("include" in patch)) setEdited(true);
  }

  function addChapter() {
    if (!draft) return;
    const last = draft.chapters[draft.chapters.length - 1];
    const start = Math.min(draft.last_page, last ? last.page_end + 1 : draft.first_page);
    const number = Math.max(0, ...draft.chapters.map((c) => c.number)) + 1;
    setDraft({ ...draft, chapters: [...draft.chapters, { chapter_id: `new-${number}`, number, title: "", page_start: start, page_end: draft.last_page, status: "preview", sections: [], include: true }] });
    setEdited(true);
  }

  async function applyEdits(): Promise<Draft> {
    if (!draft) throw new Error("Nothing to update.");
    if (!edited) return draft;
    const chosen = draft.chapters.filter((c) => c.include);
    if (!chosen.length) throw new Error("Tick at least one chapter.");
    const specs = chosen.map(({ number, title, page_start, page_end }) => ({ number, title, page_start, page_end }));
    const next = await api<Draft>(`/api/parent/drafts/${draft.draft_id}`, { method: "POST", body: JSON.stringify(specs) }, pin);
    const kept = draft.chapters.filter((c) => c.status !== "preview" && !next.chapters.some((n) => n.number === c.number));
    const merged = { ...next, chapters: [...kept, ...next.chapters.map((c) => ({ ...c, include: c.status === "preview" }))].sort((a, b) => a.number - b.number) };
    setDraft(merged); setEdited(false);
    return merged;
  }

  async function refresh() {
    setBusy(true); setError(""); setMsg("");
    try { await applyEdits(); } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }

  async function approve() {
    setBusy(true); setError(""); setMsg("");
    let added = 0;
    try {
      const current = await applyEdits();
      const todo = current.chapters.filter((c) => c.include && c.status === "preview");
      let chapters = current.chapters;
      for (const [i, c] of todo.entries()) {
        setProgress({ message: `Preparing chapter ${c.number}: ${c.title} (${i + 1} of ${todo.length})`, done: i, total: todo.length });
        const res: any = await api(`/api/parent/chapters/${c.chapter_id}/approve`, { method: "POST" }, pin);
        added += 1;
        const note = res.embed_error ? "Added. Doubts will use keyword search only." : "";
        chapters = chapters.map((x) => (x.chapter_id === c.chapter_id ? { ...x, status: res.status, include: false, note } : x));
        setDraft({ ...current, chapters });
      }
      setMsg(added === 1 ? "The chapter is ready." : `${added} chapters are ready.`);
    } catch (err) {
      setError((added ? `${added} added, then stopped: ` : "") + errorText(err));
    } finally {
      setBusy(false); setProgress(null);
    }
  }

  if (!unlocked) {
    return (
      <main>
        <h1>Parent area</h1>
        <form className="stack card" onSubmit={unlock}>
          <label>PIN <input type="password" value={pin} onChange={(e) => setPin(e.target.value)} /></label>
          <button>Unlock or set PIN</button>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
      </main>
    );
  }

  const status = (
    <>
      {progress && (
        <div className="import-progress" role="status">
          <p>{progress.message}</p>
          {progress.total > 0 ? <progress max={progress.total} value={progress.done} /> : <progress />}
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
  const selected = draft ? draft.chapters.filter((c) => c.include).length : 0;

  return (
    <main>
      <h1>Parent library</h1>
      <form className="stack card import-form" onSubmit={upload}>
        <label>Subject
          <select name="subject_id" value={subject} onChange={(e) => { setSubject(e.target.value); setLanguage(SUBJECT_LANGUAGE[e.target.value] || "en"); }}>
            {!subjects.length && <option value="math">Mathematics</option>}
            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>Book title <input name="book_title" required /></label>
        <div className="fields">
          <label>Edition <input name="edition" defaultValue="1" /></label>
          <label>Grade <input name="grade" defaultValue="7" /></label>
          <label>Language
            <select name="language" value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
              <option value="ml">Malayalam</option>
              <option value="sa">Sanskrit</option>
            </select>
          </label>
        </div>
        <label>File <input name="file" type="file" accept=".pdf,.docx,.txt,.md" /></label>
        <label>Or paste notes <textarea name="pasted_text" /></label>
        <label>This file contains
          <select name="mode" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="auto">A whole book, or let the app check</option>
            <option value="single">One chapter</option>
          </select>
        </label>
        <div className="fields">
          <label>Chapter number <input name="chapter_number" type="number" min={1} defaultValue={1} required /></label>
          <label className="wide">Chapter title{mode === "auto" ? " (optional)" : ""} <input name="chapter_title" required={mode === "single"} /></label>
        </div>
        {mode === "auto" ? (
          <p className="muted hint">If the PDF has several chapters, they are found for you. Otherwise these details are used.</p>
        ) : (
          <div className="fields">
            <label>First PDF page <input name="page_start" type="number" min={1} placeholder="1" /></label>
            <label>Last PDF page <input name="page_end" type="number" min={1} placeholder="End" /></label>
          </div>
        )}
        <label className="check"><input type="checkbox" name="ocr" defaultChecked /> Read text from scanned pages (about a minute for a whole book)</label>
        <button disabled={busy}>{busy && !draft ? "Reading…" : "Preview import"}</button>
        {!draft && status}
      </form>

      {draft && (
        <section className="card import-preview" ref={previewRef}>
          <h2>{draft.chapters.length > 1 ? `Found ${draft.chapters.length} chapters` : "Chapter preview"}</h2>
          {draft.duplicate && <p>This file was already added.</p>}
          {!draft.duplicate && draft.chapters.some((c) => c.status === "preview") && <p>Check the chapters below, then add them to the library.</p>}
          {draft.ocr_pages > 0 && <p className="muted">Text was read from {draft.ocr_pages} scanned pages. Some symbols and diagrams may be missing or misread.</p>}
          {draft.is_pdf && !draft.detected && draft.last_page - draft.first_page > 50 && (
            <p className="error">This looks long for one chapter. You can set the pages for each chapter below and use “Add another chapter”.</p>
          )}
          {draft.chapters.map((c, i) => {
            const ready = c.status !== "preview";
            return (
              <div className="draft-chapter" key={c.chapter_id}>
                {ready ? (
                  <p><strong>Chapter {c.number}: {c.title}</strong> · <Link to={`/chapter/${c.chapter_id}`}>Open chapter</Link>{c.note && <span className="muted"> · {c.note}</span>}</p>
                ) : (
                  <>
                    <div className="draft-row">
                      <input type="checkbox" aria-label={`Include chapter ${c.number}`} checked={!!c.include} disabled={busy} onChange={(e) => change(i, { include: e.target.checked })} />
                      <label>No. <input type="number" min={1} value={c.number} disabled={busy} onChange={(e) => change(i, { number: Number(e.target.value) })} /></label>
                      <label className="grow">Title <input value={c.title} disabled={busy} onChange={(e) => change(i, { title: e.target.value })} /></label>
                      {draft.is_pdf && <>
                        <label>From page <input type="number" min={draft.first_page} max={draft.last_page} value={c.page_start} disabled={busy} onChange={(e) => change(i, { page_start: Number(e.target.value) })} /></label>
                        <label>To page <input type="number" min={draft.first_page} max={draft.last_page} value={c.page_end} disabled={busy} onChange={(e) => change(i, { page_end: Number(e.target.value) })} /></label>
                      </>}
                    </div>
                    {c.sections.length > 0 && (
                      <details open={draft.chapters.length === 1}>
                        <summary>{c.sections.length} lesson {c.sections.length === 1 ? "step" : "steps"}</summary>
                        <ol>
                          {c.sections.map((s, k) => (
                            <li key={k}>
                              <strong>{s.heading}</strong>{draft.is_pdf && <span className="muted"> · page {s.page_start}</span>}
                              <p className="sample">{s.sample}{s.sample.length >= 400 ? "…" : ""}</p>
                            </li>
                          ))}
                        </ol>
                      </details>
                    )}
                  </>
                )}
              </div>
            );
          })}
          <div className="row">
            {selected > 0 && <button onClick={approve} disabled={busy}>{selected === 1 ? "Add this chapter" : `Add ${selected} chapters`}</button>}
            {edited && <button className="secondary" onClick={refresh} disabled={busy}>Update preview</button>}
            {draft.is_pdf && draft.last_page > draft.first_page && <button className="secondary" onClick={addChapter} disabled={busy}>Add another chapter</button>}
          </div>
          {status}
          {msg && <p className="success" role="status">{msg} <Link to="/">Go to the home page</Link></p>}
        </section>
      )}
      <CloudSettings pin={pin} errorText={errorText} />
      <details className="diagnostics">
        <summary>Diagnostics</summary>
        <pre>{JSON.stringify(diag, null, 2)}</pre>
        <p>Voice test uses the classroom microphone after Start class. Captions remain available if a GPU voice is missing.</p>
      </details>
    </main>
  );
}
