const SILENCE_MS = 1300; // quiet time after speech that ends the recording
const NO_SPEECH_MS = 6000; // stop waiting if nothing is said
const MAX_MS = 15000;
const MIN_SPEECH_MS = 150;
const TICK_MS = 50;

/** Watches microphone loudness and calls onDone once the speaker stops. Returns a cleanup function. */
export function watchForSilence(stream: MediaStream, onDone: () => void): () => void {
  let ctx: AudioContext;
  try {
    ctx = new AudioContext();
  } catch {
    const t = window.setTimeout(() => onDone(), 8000);
    return () => window.clearTimeout(t);
  }
  void ctx.resume().catch(() => undefined);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const buf = new Float32Array(analyser.fftSize);

  const start = performance.now();
  let floor = 0.005;
  let voiced = 0;
  let lastVoice = start;
  let heard = false;
  let peak = 0;

  const stop = () => {
    window.clearInterval(timer);
    if (ctx.state !== "closed") void ctx.close().catch(() => undefined);
  };
  const done = () => {
    stop();
    onDone();
  };

  const timer = window.setInterval(() => {
    const now = performance.now();
    const elapsed = now - start;
    if (elapsed >= MAX_MS) return done();
    // Without a running audio context we cannot judge loudness, so keep recording.
    if (ctx.state !== "running") return;

    analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length);

    // Track background noise: fall quickly, rise slowly.
    floor = rms < floor ? floor * 0.7 + rms * 0.3 : floor * 0.995 + rms * 0.005;
    floor = Math.min(Math.max(floor, 0.002), 0.03);
    const threshold = Math.max(0.012, floor * 3, heard ? peak * 0.12 : 0);

    if (rms > threshold) {
      voiced += TICK_MS;
      lastVoice = now;
      peak = Math.max(peak, rms);
      if (voiced >= MIN_SPEECH_MS) heard = true;
    } else if (!heard) {
      voiced = Math.max(0, voiced - TICK_MS / 2);
    }

    if (heard && now - lastVoice >= SILENCE_MS) done();
    else if (!heard && elapsed >= NO_SPEECH_MS) done();
  }, TICK_MS);

  return stop;
}
