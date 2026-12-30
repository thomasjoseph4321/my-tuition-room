import { FormEvent, KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { api } from "./api";
import Board from "./Board";
import BookPage from "./BookPage";
import Parent from "./Parent";
import Teacher from "./Teacher";
import { watchForSilence } from "./voice";

type Subject = { id: string; name: string; indexed: boolean; chapters: { id: string; number: number; title: string; status: string; book_title: string; edition?: string }[] };
type ChatItem = { id: string; who: "teacher" | "you"; text: string; outside?: boolean };

const SUBJECT_LOOK: Record<string, { icon: string; blurb: string }> = {
  math: { icon: "🔢", blurb: "Numbers, shapes, and puzzles" },
  english: { icon: "📘", blurb: "Stories, grammar, and writing" },
  hindi: { icon: "📙", blurb: "पाठ और बातचीत" },
  malayalam: { icon: "📗", blurb: "പാഠവും സംസാരവും" },
  science: { icon: "🔬", blurb: "Plants, experiments, and why" },
  social: { icon: "🌍", blurb: "People, places, and history" },
  cs: { icon: "💻", blurb: "Computers and coding" },
  sanskrit: { icon: "📜", blurb: "श्लोकाः and language" }
};

function newId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function rememberTurn(sessionId: string, turn: any) {
  sessionStorage.setItem("lastTurn", JSON.stringify({ sessionId, turn }));
}

function readTurn(sessionId?: string) {
  if (!sessionId) return null;
  try {
    const raw = sessionStorage.getItem("lastTurn");
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (data?.sessionId === sessionId) return data.turn;
    return null;
  } catch {
    return null;
  }
}

function savedVoice() {
  return localStorage.getItem("teacherVoice") === "male" ? "male" : "female";
}

function ttsRequest(text: string, language: string, speed: number, voice: string, turnId?: string) {
  return fetch("/api/speech/tts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, language, speed, voice, turn_id: turnId })
  });
}

const VOICE_SAMPLES: Record<string, string> = {
  en: "Hello! I am your teacher. Shall we learn something new today?",
  ml: "നമസ്കാരം! ഞാൻ നിങ്ങളുടെ അധ്യാപികയാണ്. നമുക്ക് ഇന്ന് പുതിയത് എന്തെങ്കിലും പഠിക്കാം.",
  "ml-en": "ഹലോ! ഞാൻ നിന്റെ teacher ആണ്. ഇന്ന് നമുക്ക് ഒരു equation solve ചെയ്യാം. 2x + 3 = 11 ആണെങ്കിൽ x-ന്റെ value എത്രയാണ്?",
  hi: "नमस्ते! मैं आपकी शिक्षिका हूँ। आज हम कुछ नया सीखेंगे।"
};
const VOICE_SAMPLES_MALE: Record<string, string> = {
  ...VOICE_SAMPLES,
  ml: "നമസ്കാരം! ഞാൻ നിങ്ങളുടെ അധ്യാപകനാണ്. നമുക്ക് ഇന്ന് പുതിയത് എന്തെങ്കിലും പഠിക്കാം.",
  hi: "नमस्ते! मैं आपका शिक्षक हूँ। आज हम कुछ नया सीखेंगे।"
};

function statusLabel(status: string) {
  if (status === "Speaking") return "Teacher is talking";
  if (status === "Thinking") return "Teacher is checking";
  if (status === "Listening") return "Listening to you";
  if (status === "Waiting for you") return "Your turn!";
  return status;
}

export default function App() {
  return (
    <div className="shell">
      <header className="top">
        <Link to="/" className="brand">My Tuition <span>Room</span></Link>
        <nav>
          <Link to="/profile">Me</Link>
          <Link to="/parent">Parent</Link>
        </nav>
      </header>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/chapter/:id" element={<Chapter />} />
        <Route path="/class/:sessionId" element={<Classroom />} />
        <Route path="/parent" element={<Parent />} />
      </Routes>
    </div>
  );
}

function Home() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Subject[]>("/api/subjects").then((all) => setSubjects(all.map((s) => ({ ...s, chapters: s.chapters.filter((c) => c.status !== "preview") })))).catch((e) => setError(String(e)));
  }, []);
  return (
    <main>
      <h1>Hi! What shall we learn today?</h1>
      <p className="lede">Pick a subject, then tap a chapter to start class with your teacher.</p>
      {error && <p className="error">{error}</p>}
      <div className="cards">
        {subjects.map((s) => {
          const look = SUBJECT_LOOK[s.id] || { icon: "📚", blurb: "Open a chapter" };
          return (
            <section key={s.id} className="card">
              <div className="subject-icon" aria-hidden="true">{look.icon}</div>
              <h2>{s.name}</h2>
              <p className="muted">{look.blurb}</p>
              {!s.chapters.length && <p>A parent can add this book later.</p>}
              {s.chapters.map((c) => (
                <Link key={c.id} className="chapter-link" to={`/chapter/${c.id}`}>
                  Chapter {c.number}: {c.title}
                  {c.edition === "demo-1" && <span className="sample-tag">Sample</span>}
                </Link>
              ))}
            </section>
          );
        })}
      </div>
    </main>
  );
}

function Profile() {
  const [form, setForm] = useState({ nickname: "Student", grade: "7", board: "CBSE", preferred_language: "en", speech_speed: 1, continuous_mode: true });
  const [saved, setSaved] = useState(false);
  const [voice, setVoice] = useState(savedVoice);
  const [sample, setSample] = useState("");
  const sampleAudio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => sampleAudio.current?.pause(), []);
  async function playSample() {
    sampleAudio.current?.pause();
    setSample("loading");
    try {
      const lines = voice === "male" ? VOICE_SAMPLES_MALE : VOICE_SAMPLES;
      const lang = lines[form.preferred_language] ? form.preferred_language : "en";
      const res = await ttsRequest(lines[lang], lang, form.speech_speed, voice);
      if (!res.ok) throw new Error("tts");
      const url = URL.createObjectURL(await res.blob());
      const audio = new Audio(url);
      sampleAudio.current = audio;
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
      setSample("");
    } catch {
      setSample("error");
    }
  }
  useEffect(() => {
    api<any>("/api/profile").then((p) => setForm({
      nickname: p.nickname, grade: p.grade, board: p.board, preferred_language: p.preferred_language,
      speech_speed: p.speech_speed, continuous_mode: !!p.continuous_mode
    }));
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    localStorage.setItem("teacherVoice", voice);
    await api("/api/profile", { method: "POST", body: JSON.stringify({ ...form, short_explanations: true, low_distraction: true, movement_breaks: true, encouragement: "gentle", mastery_needed: 2 }) });
    setSaved(true);
  }
  return (
    <main>
      <h1>About me</h1>
      <form className="stack card" onSubmit={submit}>
        <label>My name <input value={form.nickname} onChange={(e) => setForm({ ...form, nickname: e.target.value })} /></label>
        <label>Class <input value={form.grade} onChange={(e) => setForm({ ...form, grade: e.target.value })} /></label>
        <label>Board <input value={form.board} onChange={(e) => setForm({ ...form, board: e.target.value })} /></label>
        <label>Language
          <select value={form.preferred_language} onChange={(e) => setForm({ ...form, preferred_language: e.target.value })}>
            <option value="en">English</option>
            <option value="ml-en">English + മലയാളം</option>
            <option value="ml">Malayalam</option>
            <option value="hi">Hindi</option>
          </select>
        </label>
        {form.preferred_language === "ml-en" && <p className="muted">The teacher explains in Malayalam and keeps subject words in English. You can answer in English, Malayalam or both.</p>}
        <label>Teacher voice
          <select value={voice} onChange={(e) => { setVoice(e.target.value); setSaved(false); }}>
            <option value="female">Female</option>
            <option value="male">Male</option>
          </select>
        </label>
        <label>Teacher speaking speed <input type="range" min="0.7" max="1.3" step="0.1" value={form.speech_speed} onChange={(e) => setForm({ ...form, speech_speed: Number(e.target.value) })} /></label>
        <label><input type="checkbox" checked={form.continuous_mode} onChange={(e) => setForm({ ...form, continuous_mode: e.target.checked })} /> Keep going after each explanation</label>
        <div className="row">
          <button type="submit">Save</button>
          <button type="button" className="secondary" onClick={playSample} disabled={sample === "loading"}>Hear the voice</button>
        </div>
        {sample === "error" && <p className="error">The voice is not available right now.</p>}
        {saved && <p>Saved on this computer.</p>}
      </form>
    </main>
  );
}

function Chapter() {
  const { id } = useParams();
  const nav = useNavigate();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [lang, setLang] = useState("");
  const [savedLang, setSavedLang] = useState("");
  useEffect(() => {
    api(`/api/chapters/${id}`).then(setData).catch((e) => setError(String(e)));
    api<any>("/api/profile").then((p) => { setLang(p.preferred_language || "en"); setSavedLang(p.preferred_language || "en"); }).catch(() => undefined);
  }, [id]);
  async function start(resume: boolean) {
    setBusy(true);
    setError("");
    try {
      const pick = lang && lang !== savedLang ? `&language=${lang}` : "";
      const res: any = await api(`/api/chapters/${id}/start?resume=${resume}${pick}`, { method: "POST" });
      if (res.error) { setError(res.message); return; }
      rememberTurn(res.session.id, res.turn);
      nav(`/class/${res.session.id}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  if (error && !data) return <main><p className="error">{error}</p><p>Ask a parent to import this chapter.</p><p><Link to="/">Back to subjects</Link></p></main>;
  if (!data) return <main>Opening your chapter…</main>;
  const ch = data.chapter;
  return (
    <main>
      <section className="card">
        <h1>{ch.title}</h1>
        <p>Book: {ch.book_title} · Chapter {ch.number}</p>
        <p>About {data.estimated_minutes} minutes</p>
        {!data.source_available && <p className="error">This chapter is not ready yet. A parent needs to add the book first.</p>}
        {error && <p className="error">{error}</p>}
        <h2>Today we will learn</h2>
        <ol>
          {(data.plan?.objectives || []).map((o: any) => <li key={o.id}>{o.title}</li>)}
        </ol>
        {data.last_session && <p>You can continue from lesson step {Number(data.last_session.objective_index) + 1}.</p>}
        {lang && (
          <label className="lang-pick">Teacher speaks
            <select value={lang} disabled={busy} onChange={(e) => setLang(e.target.value)}>
              <option value="en">English</option>
              <option value="ml-en">English + മലയാളം</option>
              {savedLang === "ml" && <option value="ml">Malayalam</option>}
              {savedLang === "hi" && <option value="hi">Hindi</option>}
            </select>
          </label>
        )}
        <div className="row">
          <button className="sun" disabled={!data.source_available || busy} onClick={() => start(false)}>Start class</button>
          <button disabled={!data.last_session || busy} onClick={() => start(true)}>Continue</button>
          <button className="secondary" disabled={!data.source_available || busy} onClick={() => start(true)}>Review</button>
        </div>
      </section>
    </main>
  );
}

function Classroom() {
  const { sessionId } = useParams();
  const [session, setSession] = useState<any>(null);
  const [turn, setTurn] = useState<any>(() => readTurn(sessionId));
  const [caption, setCaption] = useState(turn?.caption || "");
  const [status, setStatus] = useState("Speaking");
  const [mode, setMode] = useState<"answer" | "doubt">("answer");
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ended, setEnded] = useState(false);
  const [hint, setHint] = useState("");
  const [messages, setMessages] = useState<ChatItem[]>(() => {
    const initial = readTurn(sessionId);
    return initial?.spokenText || initial?.caption ? [{ id: initial.turnId || "start", who: "teacher", text: initial.caption || initial.spokenText, outside: !!initial.outside }] : [];
  });
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const spokenTurn = useRef<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const stopWatching = useRef<(() => void) | null>(null);
  const speechSeq = useRef(0);
  const busyRef = useRef(false);
  const speedRef = useRef(1);
  useEffect(() => {
    api<any>("/api/profile").then((p) => { speedRef.current = Number(p?.speech_speed) || 1; }).catch(() => undefined);
  }, []);
  const sendRef = useRef<(spoken?: string) => Promise<void>>(async () => undefined);
  const finishingTalk = useRef(false);
  const reduced = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);

  function addMessage(who: "teacher" | "you", textValue: string, id = newId(), outside = false) {
    if (!textValue.trim()) return;
    setMessages((prev) => prev.some((m) => m.id === id) ? prev : [...prev, { id, who, text: textValue, outside }]);
  }

  useEffect(() => {
    if (!sessionId) return;
    api(`/api/sessions/${sessionId}`).then((data) => {
      setSession(data);
      setEnded(false);
    }).catch(() => {
      setEnded(true);
      setStatus("Waiting for you");
      setCaption("This class has ended. Please start the chapter again.");
    });
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/session/${sessionId}`);
    wsRef.current = ws;
    return () => {
      ws.close();
      speechSeq.current++;
      audioRef.current?.pause();
      stopWatching.current?.();
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [sessionId]);

  useEffect(() => {
    if (ended) return;
    if (turn?.spokenText && turn.turnId && spokenTurn.current !== turn.turnId) {
      spokenTurn.current = turn.turnId;
      if (sessionId) rememberTurn(sessionId, turn);
      addMessage("teacher", turn.caption || turn.spokenText, turn.turnId, !!turn.outside);
      speak(turn);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turn?.turnId, ended]);

  async function speak(next: any) {
    const seq = ++speechSeq.current;
    const stale = () => seq !== speechSeq.current;
    const after = (delay = 0) => {
      if (stale()) return;
      setStatus(next.waitForStudent ? "Waiting for you" : "Thinking");
      if (!next.waitForStudent) setTimeout(() => { if (!stale()) advance(); }, delay);
    };
    setCaption(next.caption || next.spokenText);
    setStatus("Speaking");
    try {
      const res = await ttsRequest(next.spokenText, next.language || session?.language || "en", speedRef.current, savedVoice(), next.turnId);
      if (stale()) return;
      if (!res.ok) return after(600);
      const blob = await res.blob();
      if (stale()) return;
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        URL.revokeObjectURL(url);
        after();
      };
      await audio.play();
    } catch {
      after(600);
    }
  }

  function markBusy(value: boolean) {
    busyRef.current = value;
    setBusy(value);
  }

  async function advance(skip = false) {
    if (!sessionId || ended || busyRef.current) return;
    markBusy(true);
    setStatus("Thinking");
    try {
      const res: any = await api(`/api/sessions/${sessionId}/continue${skip ? "?skip=true" : ""}`, { method: "POST" });
      if (res.session) setSession(res.session);
      if (res.turn) setTurn(res.turn);
      else setStatus("Waiting for you");
    } catch (err) {
      setHint(String(err).includes("ended") ? "This class has ended. Please start the chapter again." : "I could not continue just now. Please tap Continue.");
      setStatus("Waiting for you");
    } finally {
      markBusy(false);
    }
  }

  async function switchLanguage(code: string) {
    if (!sessionId || ended || busyRef.current) return;
    markBusy(true);
    stopAudio();
    setHint("");
    setStatus("Thinking");
    let carryOn = false;
    try {
      const res: any = await api(`/api/sessions/${sessionId}/language`, { method: "POST", body: JSON.stringify({ language: code }) });
      if (res.session) setSession(res.session);
      if (res.turn) setTurn(res.turn);
      else {
        setStatus("Waiting for you");
        carryOn = ["INTRO", "TEACH"].includes(res.session?.state);
      }
    } catch {
      setHint("I could not change the language just now. Please try again.");
      setStatus("Waiting for you");
    } finally {
      markBusy(false);
    }
    if (carryOn) await advance();
  }

  async function send(spoken?: string) {
    const answer = (spoken ?? text).trim();
    if (!sessionId) return;
    if (ended) {
      setHint("This class has ended. Please start the chapter again.");
      return;
    }
    if (!answer) {
      setHint("Type your answer first, then tap Send.");
      return;
    }
    if (busyRef.current) {
      if (spoken) setText(spoken);
      return;
    }
    markBusy(true);
    setHint("Sending…");
    stopAudio();
    setStatus("Thinking");
    setText("");
    addMessage("you", answer);
    const eventId = newId();
    try {
      const res: any = await api(`/api/sessions/${sessionId}/student`, { method: "POST", body: JSON.stringify({ text: answer, mode, event_id: eventId }) });
      setHint("");
      setMode("answer");
      if (res.session) setSession(res.session);
      if (res.turn) setTurn(res.turn);
      if (res.confirm) {
        setCaption(res.message);
        addMessage("teacher", res.message);
        setStatus("Waiting for you");
      } else if (!res.turn) {
        setStatus("Waiting for you");
      }
    } catch (err) {
      const message = String(err);
      setText(answer);
      setHint(message.includes("ended") ? "This class has ended. Please start the chapter again." : "I could not send that. Please try again.");
      setStatus("Waiting for you");
    } finally {
      markBusy(false);
    }
  }
  sendRef.current = send;

  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  function stopAudio() {
    speechSeq.current++;
    audioRef.current?.pause();
    audioRef.current = null;
    if (sessionId && !ended) {
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(JSON.stringify({ type: "interrupt" }));
      else api(`/api/sessions/${sessionId}/interrupt`, { method: "POST" }).catch(() => undefined);
    }
  }

  function releaseMic() {
    stopWatching.current?.();
    stopWatching.current = null;
    recorderRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }

  async function finishTalk() {
    if (finishingTalk.current) return;
    finishingTalk.current = true;
    const rec = recorderRef.current;
    let heard = "";
    stopWatching.current?.();
    stopWatching.current = null;
    try {
      if (rec && rec.state !== "inactive") {
        await new Promise<void>((resolve) => {
          rec.onstop = () => resolve();
          rec.stop();
        });
      }
      const mime = rec?.mimeType || "audio/webm";
      const blob = new Blob(chunksRef.current, { type: mime });
      releaseMic();
      setListening(false);
      if (!blob.size) {
        setHint("I did not hear anything. Tap Talk and speak.");
        setStatus("Waiting for you");
        return;
      }
      setStatus("Thinking");
      setHint("Listening finished. Turning your words into text…");
      const fd = new FormData();
      fd.append("audio", blob, "clip.webm");
      fd.append("language", session?.language || "en");
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 45000);
      const res = await fetch("/api/speech/stt", { method: "POST", body: fd, signal: controller.signal });
      window.clearTimeout(timer);
      if (!res.ok) throw new Error("stt failed");
      const data = await res.json();
      heard = (data.text || "").trim();
      if (!heard) setHint("I could not catch the words. Tap Talk to try again, or type instead.");
    } catch {
      setHint("I could not turn that speech into text. You can type instead.");
    } finally {
      releaseMic();
      setListening(false);
      setStatus("Waiting for you");
      finishingTalk.current = false;
    }
    if (heard) await sendRef.current(heard);
  }

  async function talk() {
    if (ended) return;
    if (listening) {
      await finishTalk();
      return;
    }
    if (busyRef.current || finishingTalk.current) return;
    stopAudio();
    setListening(true);
    setStatus("Listening");
    setHint("I am listening. I will send your words when you stop speaking.");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size) chunksRef.current.push(e.data);
      };
      recorderRef.current = rec;
      streamRef.current = stream;
      rec.start();
      stopWatching.current = watchForSilence(stream, () => { finishTalk(); });
    } catch {
      releaseMic();
      setListening(false);
      setStatus("Waiting for you");
      setHint("Microphone is unavailable. You can type your answer.");
    }
  }

  const messagesRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = messagesRef.current;
    const last = box?.lastElementChild as HTMLElement | null;
    // Keep the start of the newest message in view.
    if (box && last) box.scrollTop = Math.min(box.scrollHeight - box.clientHeight, last.offsetTop - 4);
  }, [messages.length]);

  if (ended) {
    return (
      <main>
        <section className="ended">
          <h1>This class has ended</h1>
          <p>Please go back and start the chapter again. Your new answers will be saved.</p>
          <Link to="/"><button>Back to subjects</button></Link>
        </section>
      </main>
    );
  }

  const question = turn?.questionText || session?.pending_question_text;
  const hasDiagram = (ops: any) => (ops || []).some((op: any) => op.op === "diagram");
  // A turn saved before diagrams existed gives way to the refreshed board.
  const staleBoard = turn?.boardOps && !hasDiagram(turn.boardOps) && hasDiagram(session?.board) && turn.boardOps[0]?.text === session.board[0]?.text;
  const boardOps = (staleBoard ? session.board : turn?.boardOps) || session?.board || [];
  const bookPage = turn?.bookPage || session?.bookPage;
  const lang = session?.language || turn?.language || "en";
  const mixed = lang === "ml-en";

  return (
    <main className="classroom">
      <div className="class-bar">
        <div className="pill">Lesson step {(session?.objective_index ?? 0) + 1}</div>
        <label className="pill lang-switch">
          <span>Language</span>
          <select value={lang} disabled={busy || listening || !session} onChange={(e) => switchLanguage(e.target.value)}>
            <option value="en">English</option>
            <option value="ml-en">English + മലയാളം</option>
            {lang === "ml" && <option value="ml">Malayalam</option>}
            {lang === "hi" && <option value="hi">Hindi</option>}
          </select>
        </label>
        <div className="pill status-pill">{statusLabel(status)}</div>
      </div>
      <div className="class-grid">
        <aside className="teacher-card">
          <Teacher speaking={status === "Speaking"} listening={listening} reducedMotion={reduced} />
          <p className="teacher-name">Your teacher</p>
        </aside>
        <section className="chat-card">
          <div className="messages" ref={messagesRef}>
            {messages.map((m) => (
              <div key={m.id} className={`bubble ${m.who}`}>
                <span className="who">{m.who === "teacher" ? (m.outside ? "Teacher · answer from ChatGPT" : "Teacher") : "You"}</span>
                {m.text}
              </div>
            ))}
          </div>
          <Board ops={boardOps} reveal={session?.board_reveal || 1}>
            {bookPage?.pages?.length > 0 && <BookPage key={bookPage.chapterId} info={bookPage} />}
          </Board>
          <div className="chat-foot">
          {question && <p className="question">Question: {question}</p>}
          {question && (
            <div className="help-row">
              <button className="help-btn" disabled={busy || listening} onClick={() => send("I don't understand. Please explain again.")}>Explain again</button>
              <button className="help-btn" disabled={busy || listening} onClick={() => send("Please repeat.")}>Repeat</button>
            </div>
          )}
          {hint && <p className="error">{hint}</p>}
          <div className="chips">
            {(turn?.sourceChips || []).map((c: any, i: number) => (
              <span key={i}>{c.book} · {c.chapter} · p.{c.page}</span>
            ))}
          </div>
          </div>
        </section>
      <section className="composer">
        <div className="row">
          <button className={mode === "answer" ? "on" : ""} onClick={() => setMode("answer")}>I want to answer</button>
          <button className={mode === "doubt" ? "on coral" : "coral"} onClick={() => setMode("doubt")}>I have a doubt</button>
        </div>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onComposerKey}
          placeholder={mixed ? (mode === "doubt" ? "Type your doubt in English or Malayalam" : "Type your answer in English or Malayalam") : mode === "doubt" ? "Type your doubt here" : "Type your answer here"}
        />
        <div className="row">
          <button className="mic" onClick={talk} disabled={busy && !listening}>{listening ? "Stop" : "Talk"}</button>
          <button className="send-btn" onClick={() => send()} disabled={busy || listening}>Send</button>
          <button className="secondary" onClick={() => { if (listening) finishTalk(); else stopAudio(); }}>{listening ? "Stop listening" : "Stop talking"}</button>
          <button className="sun" onClick={() => advance(true)} disabled={busy}>Continue</button>
        </div>
      </section>
      </div>
    </main>
  );
}
