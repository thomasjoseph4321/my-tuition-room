import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";

type Cloud = {
  connected: boolean; from_env: boolean; enabled: boolean; model: string; daily_limit: number; used_today: number;
  last_error: string; recent: { at: string; question: string }[]; models: { id: string; label: string }[];
};

export default function CloudSettings({ pin, errorText }: { pin: string; errorText: (e: unknown) => string }) {
  const [data, setData] = useState<Cloud | null>(null);
  const [key, setKey] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [model, setModel] = useState("");
  const [limit, setLimit] = useState("30");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  function load(d: Cloud) {
    setData(d); setEnabled(d.connected ? d.enabled : true); setModel(d.model); setLimit(String(d.daily_limit));
  }
  useEffect(() => { api<Cloud>("/api/parent/cloud", {}, pin).then(load).catch((e) => setError(errorText(e))); }, [pin]);

  async function run(options: RequestInit, done: (d: Cloud) => string) {
    setBusy(true); setError(""); setMsg("");
    try {
      const d = await api<Cloud>("/api/parent/cloud", options, pin);
      load(d); setKey(""); setMsg(done(d));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function save(e: FormEvent) {
    e.preventDefault();
    run({ method: "POST", body: JSON.stringify({ api_key: key, enabled, model, daily_limit: Number(limit) }) },
      (d) => d.enabled ? "Saved. ChatGPT will help when the book has no answer." : "Saved. ChatGPT help is turned off.");
  }

  return (
    <form className="stack card cloud-settings" onSubmit={save}>
      <h2>ChatGPT help for doubts</h2>
      <p className="muted">When your child asks something the textbook cannot answer, the teacher asks ChatGPT and reads out its explanation. Lessons and normal questions stay on this computer.</p>
      {data && <>
        <p><strong>{!data.connected ? "Not connected" : data.enabled ? "Connected and on" : "Connected but turned off"}</strong>
          {data.connected && <span className="muted"> · {data.used_today} of {data.daily_limit} questions used today</span>}</p>
        {data.last_error && !error && <p className="error">Last problem: {data.last_error} The local teacher answered instead.</p>}
        <label>{data.connected ? "Replace API key (optional)" : "OpenAI API key"}
          <input type="password" name="openai_key" autoComplete="off" spellCheck={false} placeholder="sk-…" value={key} required={!data.connected} onChange={(e) => setKey(e.target.value)} />
        </label>
        {!data.connected && <p className="muted hint">Create a key at <a href="https://platform.openai.com/api-keys" target="_blank" rel="noreferrer">platform.openai.com/api-keys</a> and add credit there. It is billed separately from a ChatGPT subscription.</p>}
        <div className="fields">
          <label className="wide">Model
            <select value={model} onChange={(e) => setModel(e.target.value)}>
              {data.models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          </label>
          <label>Questions per day <input type="number" min={1} max={500} required value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
        </div>
        {data.connected && <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Use ChatGPT for doubts the book cannot answer</label>}
        <p className="muted hint">For these questions only, your child's question, the last few messages and a short part of the textbook are sent to OpenAI. The name on the "Me" page, email addresses and phone numbers are removed first. If the internet is down or the daily limit is reached, the local teacher answers.</p>
        <div className="row">
          <button disabled={busy}>{busy ? "Checking…" : data.connected ? "Save changes" : "Connect"}</button>
          {data.connected && !data.from_env && <button type="button" className="secondary" disabled={busy} onClick={() => run({ method: "DELETE" }, () => "Disconnected. The API key was removed from this computer.")}>Disconnect</button>}
        </div>
        {data.recent.length > 0 && (
          <details>
            <summary>Recent questions sent to ChatGPT</summary>
            <ul>{data.recent.map((r, i) => <li key={i}>{r.question} <span className="muted">· {new Date(r.at).toLocaleString()}</span></li>)}</ul>
          </details>
        )}
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      {msg && <p className="success" role="status">{msg}</p>}
    </form>
  );
}
