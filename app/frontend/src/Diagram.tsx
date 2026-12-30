import { Component, ComponentType, ReactNode } from "react";

export type DiagramSpec = { kind: string; [key: string]: any };
type P = [number, number];

const CHALK = "#f4fbf6";
const DIM = "#a9d3c0";
const C = ["#ffd166", "#7fd1ff", "#ff9e8a", "#c9b6ff"];
const FILL = "rgba(255,255,255,0.08)";

const rad = (d: number) => (d * Math.PI) / 180;
const polar = (o: P, r: number, deg: number): P => [o[0] + r * Math.cos(rad(deg)), o[1] - r * Math.sin(rad(deg))];
const angleOf = (a: P, b: P) => (Math.atan2(a[1] - b[1], b[0] - a[0]) * 180) / Math.PI;
const dist = (a: P, b: P) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const mid = (a: P, b: P): P => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
const pts = (p: P[]) => p.map((q) => q.join(",")).join(" ");

function Svg({ h = 300, label, children }: { h?: number; label: string; children: ReactNode }) {
  return (
    <svg className="diagram-svg" viewBox={`0 0 560 ${h}`} role="img" aria-label={label}>
      {children}
    </svg>
  );
}
function T({ x, y, children, c = CHALK, s = 18, a = "middle", b = false, halo = false }: { x: number; y: number; children: ReactNode; c?: string; s?: number; a?: "start" | "middle" | "end"; b?: boolean; halo?: boolean }) {
  return <text x={x} y={y} fill={c} fontSize={s} textAnchor={a} dominantBaseline="middle" fontWeight={b ? 700 : 500} stroke={halo ? "#1d6b4f" : undefined} strokeWidth={halo ? 6 : undefined} strokeLinejoin="round" paintOrder="stroke">{children}</text>;
}
function L({ p, q, c = CHALK, w = 3, dash }: { p: P; q: P; c?: string; w?: number; dash?: string }) {
  return <line x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke={c} strokeWidth={w} strokeDasharray={dash} strokeLinecap="round" />;
}
function Dot({ p, c = CHALK, r = 5 }: { p: P; c?: string; r?: number }) {
  return <circle cx={p[0]} cy={p[1]} r={r} fill={c} />;
}
function Arc({ o, r, from, to, c = CHALK, w = 2.5, dash, fill }: { o: P; r: number; from: number; to: number; c?: string; w?: number; dash?: string; fill?: string }) {
  const a = polar(o, r, from), b = polar(o, r, to);
  const d = `A ${r} ${r} 0 ${to - from > 180 ? 1 : 0} 0 ${b[0]} ${b[1]}`;
  return (
    <g>
      {fill && <path d={`M ${o[0]} ${o[1]} L ${a[0]} ${a[1]} ${d} Z`} fill={fill} opacity={0.3} />}
      <path d={`M ${a[0]} ${a[1]} ${d}`} fill="none" stroke={c} strokeWidth={w} strokeDasharray={dash} strokeLinecap="round" />
    </g>
  );
}
function Arrow({ p, q, c = CHALK, w = 3 }: { p: P; q: P; c?: string; w?: number }) {
  const a = angleOf(p, q);
  return (
    <g>
      <L p={p} q={polar(q, 6, a + 180)} c={c} w={w} />
      <polygon points={pts([q, polar(q, 13, a + 155), polar(q, 13, a + 205)])} fill={c} />
    </g>
  );
}
function Ticks({ p, q, n, c }: { p: P; q: P; n: number; c: string }) {
  const m = mid(p, q), a = angleOf(p, q);
  return (
    <g>
      {Array.from({ length: n }, (_, i) => {
        const o = polar(m, (i - (n - 1) / 2) * 7, a);
        return <L key={i} p={polar(o, 8, a + 90)} q={polar(o, 8, a - 90)} c={c} w={2.5} />;
      })}
    </g>
  );
}
function RightAngle({ o, dir, c = C[0], s = 16 }: { o: P; dir: number; c?: string; s?: number }) {
  const a = polar(o, s, dir), b = polar(a, s, dir + 90), d = polar(o, s, dir + 90);
  return <polyline points={pts([a, b, d])} fill="none" stroke={c} strokeWidth={2.5} />;
}
// The congruence sign, drawn so it looks the same in every font.
const Same = ({ y = 140 }: { y?: number }) => (
  <g>
    <path d={`M 269 ${y - 7} q 5 -8 11 -2 q 6 6 11 -2`} fill="none" stroke={DIM} strokeWidth={3} strokeLinecap="round" />
    <L p={[269, y + 1]} q={[291, y + 1]} c={DIM} /><L p={[269, y + 9]} q={[291, y + 9]} c={DIM} />
  </g>
);

function Fig({ caption, children }: { caption?: string; children: ReactNode }) {
  return (
    <figure className="diagram">
      {children}
      {caption && <figcaption>{caption}</figcaption>}
    </figure>
  );
}

// ---------- geometry ----------

function Triangles({ d }: { d: DiagramSpec }) {
  const raw: P[] = d.points;
  const xs = raw.map((p) => p[0]), ys = raw.map((p) => p[1]);
  const minX = Math.min(...xs), w = Math.max(...xs) - minX, h = Math.max(...ys);
  const k = Math.min(165 / w, 150 / h), base = 40 + h * k;
  const sides = Object.keys(d.sides || {});
  const angles = Object.keys(d.angles || {});
  const names: string[] = d.names || [];
  const draw = (cx: number, which: number) => {
    const v: P[] = raw.map((p) => [cx - (w * k) / 2 + (p[0] - minX) * k, base - p[1] * k]);
    const g: P = [(v[0][0] + v[1][0] + v[2][0]) / 3, (v[0][1] + v[1][1] + v[2][1]) / 3];
    return (
      <g key={which}>
        <polygon points={pts(v)} fill={FILL} stroke={sides.length && d.rule ? DIM : CHALK} strokeWidth={2.5} strokeLinejoin="round" />
        {angles.map((key, i) => {
          const n = Number(key), o = v[n];
          let a1 = angleOf(o, v[(n + 1) % 3]), a2 = angleOf(o, v[(n + 2) % 3]);
          if ((a2 - a1 + 360) % 360 > 180) [a1, a2] = [a2, a1];
          const span = (a2 - a1 + 360) % 360;
          const col = d.rule ? C[(i + 2) % 4] : C[i];
          const label = d.angles[key];
          const right = d.rule === "RHS";
          const lp = polar(o, Math.min(Math.max(13 / Math.tan(rad(span / 2)) + 8, 42), 70), a1 + span / 2);
          return (
            <g key={key}>
              {right ? <RightAngle o={o} dir={a1} c={col} /> : <Arc o={o} r={24} from={a1} to={a1 + span} c={col} fill={col} />}
              {!right && i > 0 && <Arc o={o} r={18} from={a1} to={a1 + span} c={col} w={2} />}
              {!right && i > 1 && <Arc o={o} r={12} from={a1} to={a1 + span} c={col} w={2} />}
              {label && <T x={lp[0]} y={lp[1]} c={col} s={15} b>{label}</T>}
            </g>
          );
        })}
        {sides.map((key, i) => {
          const n = Number(key), p = v[n], q = v[(n + 1) % 3], m = mid(p, q);
          let nrm = angleOf(p, q) + 90;
          if (dist(polar(m, 10, nrm), g) < dist(m, g)) nrm += 180;
          const nx = Math.abs(Math.cos(rad(nrm))), ny = Math.abs(Math.sin(rad(nrm)));
          const half = String(d.sides[key] || "").length * 4.5;
          const lp = polar(m, 14 + nx * half + ny * 9, nrm);
          const label = which === 1 && names.length && d.sides[key] ? "?" : d.sides[key];
          return (
            <g key={key}>
              <L p={p} q={q} c={C[i]} w={4.5} />
              <Ticks p={p} q={q} n={i + 1} c={C[i]} />
              {label && <T x={lp[0]} y={lp[1]} c={C[i]} s={16} b>{label}</T>}
            </g>
          );
        })}
        {names[which] && v.map((p, i) => {
          const lp = polar(p, 18, angleOf(g, p));
          return <T key={i} x={lp[0]} y={lp[1]} b>{names[which][i]}</T>;
        })}
      </g>
    );
  };
  const cap: Record<string, string> = {
    SSS: "All three matching sides are equal",
    SAS: "Two matching sides and the angle between them are equal",
    ASA: "Two matching angles and the side between them are equal",
    AAS: "Two matching angles and a matching side are equal",
    RHS: "A right angle, equal hypotenuses and one more equal side"
  };
  return (
    <Fig caption={cap[d.rule] || "Matching sides and angles have the same colour and marks"}>
      <Svg h={base + 42} label="Two congruent triangles">{draw(135, 0)}<Same y={base - (h * k) / 2} />{draw(425, 1)}</Svg>
    </Fig>
  );
}

function Shapes({ d }: { d: DiagramSpec }) {
  const one = (x: number, c: string) => d.shape === "coin" ? (
    <g transform={`translate(${x},130)`}>
      <circle r={72} fill={c} fillOpacity={0.2} stroke={c} strokeWidth={4} />
      <circle r={58} fill="none" stroke={c} strokeWidth={2} strokeDasharray="4 6" />
      <T x={0} y={2} s={40} c={c} b>₹5</T>
    </g>
  ) : (
    <polygon transform={`translate(${x},130)`} points="-60,70 -60,-10 0,-70 60,-10 60,70 18,70 18,20 -18,20 -18,70" fill={c} fillOpacity={0.2} stroke={c} strokeWidth={4} strokeLinejoin="round" />
  );
  return <Fig caption="Same shape and same size"><Svg h={250} label="Two identical figures">{one(140, C[0])}<Same y={130} />{one(420, C[1])}</Svg></Fig>;
}

function Segments({ d }: { d: DiagramSpec }) {
  return (
    <Fig caption="Both line segments have the same length">
      <Svg h={220} label="Two equal line segments">
        {[70, 160].map((y, i) => (
          <g key={y}>
            <L p={[130, y]} q={[430, y]} c={C[i]} w={5} />
            <Dot p={[130, y]} c={C[i]} r={7} /><Dot p={[430, y]} c={C[i]} r={7} />
            <Ticks p={[130, y]} q={[430, y]} n={1} c={C[i]} />
            {d.label && <T x={280} y={y - 28} c={C[i]} b>{d.label}</T>}
          </g>
        ))}
        <L p={[130, 80]} q={[130, 150]} c={DIM} w={1.5} dash="5 6" /><L p={[430, 80]} q={[430, 150]} c={DIM} w={1.5} dash="5 6" />
      </Svg>
    </Fig>
  );
}

function AngleShape({ o, len, deg, rot = 0, c, label }: { o: P; len: number; deg: number; rot?: number; c: string; label?: string }) {
  const lp = deg < 40 ? polar(o, 70, rot - 20) : polar(o, 64, rot + deg / 2);
  return (
    <g>
      <Arc o={o} r={38} from={rot} to={rot + deg} c={c} fill={c} />
      <Arrow p={o} q={polar(o, len, rot)} /><Arrow p={o} q={polar(o, len, rot + deg)} />
      <Dot p={o} />
      {label && <T x={lp[0]} y={lp[1]} c={c} b>{label}</T>}
    </g>
  );
}

function Angles({ d }: { d: DiagramSpec }) {
  const a = d.angle, len = Math.min(160, 210 / (1 - Math.min(0, Math.cos(rad(a)))));
  const left = Math.min(0, len * Math.cos(rad(a))), width = len - left;
  const top = a >= 90 ? len : len * Math.sin(rad(a));
  const y = 30 + top;
  return (
    <Fig caption="Both angles have the same measure">
      <Svg h={y + 50} label="Two equal angles">
        <AngleShape o={[135 - width / 2 - left, y]} len={len} deg={a} c={C[0]} label={d.label} />
        <Same y={y - top / 2} />
        <AngleShape o={[425 - width / 2 - left, y]} len={len} deg={a} c={C[0]} label={d.label} />
      </Svg>
    </Fig>
  );
}

function Rectangles({ d }: { d: DiagramSpec }) {
  const r = Math.min(Math.max(d.ratio, 1), 3);
  const w = Math.min(170, 150 * r), h = w / r, y = 120 - h / 2;
  return (
    <Fig caption={r === 1 ? "Matching sides are equal" : "Matching lengths and breadths are equal"}>
      <Svg h={250} label="Two equal rectangles">
        {[140, 430].map((cx) => (
          <g key={cx}>
            <rect x={cx - w / 2} y={y} width={w} height={h} fill={FILL} stroke={DIM} strokeWidth={2.5} />
            <L p={[cx - w / 2, y + h]} q={[cx + w / 2, y + h]} c={C[0]} w={5} />
            <L p={[cx - w / 2, y]} q={[cx - w / 2, y + h]} c={C[1]} w={5} />
            <Ticks p={[cx - w / 2, y + h]} q={[cx + w / 2, y + h]} n={1} c={C[0]} />
            <Ticks p={[cx - w / 2, y]} q={[cx - w / 2, y + h]} n={r === 1 ? 1 : 2} c={C[1]} />
            {d.w && <T x={cx} y={y + h + 26} c={C[0]} b>{d.w}</T>}
            {d.h && <T x={cx - w / 2 + 16} y={y + h / 2} c={C[1]} a="start" b>{d.h}</T>}
          </g>
        ))}
        <Same y={120} />
      </Svg>
    </Fig>
  );
}

function Circles({ d }: { d: DiagramSpec }) {
  return (
    <Fig caption="Both circles have the same radius">
      <Svg h={230} label="Two equal circles">
        {[135, 425].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy={115} r={90} fill={FILL} stroke={CHALK} strokeWidth={3} />
            <L p={[cx, 115]} q={[cx + 90, 115]} c={C[0]} w={4.5} />
            <Dot p={[cx, 115]} />
            <T x={cx + 42} y={95} c={C[0]} b s={17}>{d.label || "r"}</T>
          </g>
        ))}
        <Same y={115} />
      </Svg>
    </Fig>
  );
}

function Perpendicular({ d }: { d: DiagramSpec }) {
  const y = 210, o: P = [280, y];
  if (d.outside) {
    const top: P = [280, 60], r = dist(top, [200, y]), a = angleOf(top, [200, y]);
    const low: P = [280, y + 80];
    return (
      <Fig caption="The perpendicular from the outside point meets the line at 90°">
        <Svg h={310} label="Perpendicular from a point outside a line">
          <L p={[70, y]} q={[490, y]} />
          <Arc o={top} r={r} from={a - 8} to={-180 - a + 8} c={C[1]} dash="6 6" />
          <Arc o={[200, y]} r={dist([200, y], low)} from={-55} to={-35} c={C[1]} />
          <Arc o={[360, y]} r={dist([360, y], low)} from={215} to={235} c={C[1]} />
          <L p={top} q={low} c={C[0]} w={4} />
          <RightAngle o={o} dir={0} />
          <Dot p={top} c={C[0]} r={7} /><Dot p={[200, y]} c={C[1]} /><Dot p={[360, y]} c={C[1]} />
          <T x={325} y={y - 22} c={C[0]} b>90°</T>
        </Svg>
      </Fig>
    );
  }
  const top: P = [280, 90], r = dist([190, y], top);
  return (
    <Fig caption="A perpendicular meets the line at 90°">
      <Svg h={260} label="Perpendicular at a point on a line">
        <L p={[70, y]} q={[490, y]} />
        <Arc o={o} r={90} from={0} to={180} c={C[1]} dash="6 6" />
        <Arc o={[190, y]} r={r} from={45} to={62} c={C[1]} />
        <Arc o={[370, y]} r={r} from={118} to={135} c={C[1]} />
        <Arrow p={o} q={[280, 30]} c={C[0]} w={4} />
        <RightAngle o={o} dir={0} />
        <Dot p={o} c={C[0]} r={7} /><Dot p={[190, y]} c={C[1]} /><Dot p={[370, y]} c={C[1]} />
        <T x={325} y={y - 22} c={C[0]} b>90°</T>
      </Svg>
    </Fig>
  );
}

function Bisector() {
  const a: P = [150, 150], b: P = [410, 150], r = 170, ang = (Math.acos(130 / 170) * 180) / Math.PI;
  return (
    <Fig caption="The perpendicular bisector cuts the segment into two equal halves at 90°">
      <Svg h={300} label="Perpendicular bisector of a line segment">
        <L p={a} q={b} w={4} />
        {[ang, -ang].map((t) => <Arc key={t} o={a} r={r} from={t - 10} to={t + 10} c={C[1]} />)}
        {[180 - ang, 180 + ang].map((t) => <Arc key={t} o={b} r={r} from={t - 10} to={t + 10} c={C[1]} />)}
        <L p={[280, 15]} q={[280, 285]} c={C[0]} w={4} />
        <RightAngle o={[280, 150]} dir={0} />
        <Ticks p={a} q={[280, 150]} n={1} c={C[2]} /><Ticks p={[280, 150]} q={b} n={1} c={C[2]} />
        <Dot p={a} r={7} /><Dot p={b} r={7} />
      </Svg>
    </Fig>
  );
}

function CopyAngle() {
  const one = (x: number) => {
    const o: P = [x, 200], m = polar(o, 100, 0), n = polar(o, 100, 50), t = angleOf(m, n);
    return (
      <g>
        <AngleShape o={o} len={180} deg={50} c={C[0]} />
        <Arc o={o} r={100} from={-6} to={62} c={C[1]} dash="6 6" />
        <Arc o={m} r={dist(m, n)} from={t - 10} to={t + 10} c={C[2]} />
        <Dot p={m} c={C[1]} /><Dot p={n} c={C[2]} />
      </g>
    );
  };
  return <Fig caption="Copy the same arc and the same gap to get an equal angle"><Svg h={250} label="Copying an angle">{one(50)}<Same y={140} />{one(330)}<T x={140} y={232} c={DIM} s={16}>Given angle</T><T x={420} y={232} c={DIM} s={16}>Copy</T></Svg></Fig>;
}

function AngleBisector() {
  const o: P = [150, 240], m = polar(o, 110, 0), n = polar(o, 110, 70), f = polar(o, 210, 35), r = dist(m, f);
  return (
    <Fig caption="The bisector divides the angle into two equal angles">
      <Svg h={280} label="Bisector of an angle">
        <Arc o={o} r={50} from={0} to={35} c={C[0]} fill={C[0]} /><Arc o={o} r={50} from={35} to={70} c={C[2]} fill={C[2]} />
        <Arrow p={o} q={polar(o, 290, 0)} /><Arrow p={o} q={polar(o, 240, 70)} />
        <Arc o={o} r={110} from={-5} to={76} c={C[1]} dash="6 6" />
        <Arc o={m} r={r} from={angleOf(m, f) - 9} to={angleOf(m, f) + 9} c={C[1]} />
        <Arc o={n} r={r} from={angleOf(n, f) - 9} to={angleOf(n, f) + 9} c={C[1]} />
        <Arrow p={o} q={polar(o, 280, 35)} c={C[0]} w={4} />
        <Dot p={o} /><Dot p={m} c={C[1]} /><Dot p={n} c={C[1]} /><Dot p={f} c={C[0]} />
      </Svg>
    </Fig>
  );
}

function ConstructAngle({ d }: { d: DiagramSpec }) {
  const deg = d.angle, r = 130, o: P = [deg > 90 ? 270 : 170, 250];
  const marks = deg > 60 ? [60, 120] : [60];
  const guides = deg === 45 ? [60, 120, 90] : deg === 135 ? [60, 120, 90, 180] : deg === 150 ? [60, 120, 180] : marks;
  const lp = polar(o, deg < 45 ? 100 : 80, deg > 90 ? deg * 0.22 : deg / 2);
  const cap = deg === 60 ? "Equal arcs make an angle of 60°" : deg === 120 ? "Two equal steps of 60° make 120°" : `Bisecting gives an angle of ${deg}°`;
  return (
    <Fig caption={cap}>
      <Svg h={290} label={`Construction of a ${deg} degree angle`}>
        <Arc o={o} r={46} from={0} to={deg} c={C[0]} fill={C[0]} />
        <Arrow p={o} q={polar(o, 260, 0)} />
        <Arc o={o} r={r} from={-5} to={Math.min(180, Math.max(...guides, deg) + 15)} c={C[1]} dash="6 6" />
        {marks.map((mk) => {
          const c = polar(o, r, mk - 60), t = polar(o, r, mk), a = angleOf(c, t);
          return <g key={mk}><Arc o={c} r={r} from={a - 10} to={a + 10} c={C[2]} /><Dot p={t} c={C[2]} /></g>;
        })}
        {guides.filter((g) => g !== deg).map((g) => <L key={g} p={o} q={polar(o, g === 180 ? 160 : 190, g)} c={DIM} w={1.5} dash="4 6" />)}
        <Arrow p={o} q={polar(o, 235, deg)} c={C[0]} w={4} />
        <Dot p={o} /><Dot p={polar(o, r, 0)} c={C[1]} />
        <T x={lp[0]} y={lp[1]} c={C[0]} b halo s={deg < 45 ? 15 : 18}>{deg}°</T>
      </Svg>
    </Fig>
  );
}

function Parallel({ d }: { d: DiagramSpec }) {
  const y1 = 80, y2 = 220;
  const chev = (x: number, y: number, c: string) => <polyline points={`${x - 7},${y - 8} ${x + 5},${y} ${x - 7},${y + 8}`} fill="none" stroke={c} strokeWidth={3} />;
  const lines = <g><L p={[60, y2]} q={[500, y2]} w={3.5} /><L p={[60, y1]} q={[500, y1]} c={C[1]} w={3.5} />{chev(430, y1, C[1])}{chev(430, y2, CHALK)}</g>;
  if (d.mode === "distance") {
    return (
      <Fig caption="Two right angles keep the lines the same distance apart">
        <Svg h={270} label="Parallel lines at a given distance">
          {lines}
          <L p={[230, y1]} q={[230, y2]} c={C[0]} w={3} dash="8 6" />
          <RightAngle o={[230, y2]} dir={0} /><RightAngle o={[230, y1]} dir={270} />
          <Dot p={[230, y1]} c={C[0]} /><Dot p={[230, y2]} c={C[0]} />
          <T x={250} y={150} c={C[0]} a="start" b>{d.label || "distance"}</T>
        </Svg>
      </Fig>
    );
  }
  const lo: P = [230, y2], hi = polar(lo, 140 / Math.sin(rad(60)), 60);
  return (
    <Fig caption="Equal alternate angles on a crossing line make the lines parallel">
      <Svg h={290} label="Parallel line through a given point">
        {lines}
        <L p={polar(lo, 50, 240)} q={polar(hi, 55, 60)} c={DIM} w={2.5} />
        <Arc o={lo} r={42} from={0} to={60} c={C[0]} fill={C[0]} />
        <Arc o={hi} r={42} from={180} to={240} c={C[0]} fill={C[0]} />
        <Dot p={lo} /><Dot p={hi} c={C[2]} r={8} />
        <T x={hi[0] - 16} y={hi[1] - 22} c={C[2]} a="end" b s={16}>given point</T>
      </Svg>
    </Fig>
  );
}

function Tiles({ d }: { d: DiagramSpec }) {
  const rows = d.rows, cols = d.cols, s = Math.min(44, 440 / cols, 230 / rows);
  const x0 = 280 - (cols * s) / 2, y0 = 20;
  const vert = rows % 2 === 0;
  const tiles: ReactNode[] = [];
  for (let r = 0; r < rows; r += vert ? 2 : 1)
    for (let c = 0; c < cols; c += vert ? 1 : 2) {
      const col = C[((vert ? r / 2 + c : c / 2 + r) % 3)];
      tiles.push(<rect key={`${r}-${c}`} x={x0 + c * s + 2} y={y0 + r * s + 2} width={(vert ? s : 2 * s) - 4} height={(vert ? 2 * s : s) - 4} rx={5} fill={col} fillOpacity={0.55} stroke={col} strokeWidth={2} />);
    }
  return <Fig caption={`A ${rows} × ${cols} grid covered with 2 × 1 tiles, with no gaps or overlaps`}><Svg h={rows * s + 40} label="Tiled grid">{tiles}</Svg></Fig>;
}

function Hexagons() {
  const r = 38, out: ReactNode[] = [];
  for (let c = 0; c < 7; c++)
    for (let i = 0; i < 3; i++) {
      const o: P = [110 + c * r * 1.5, 55 + i * r * 1.732 + (c % 2) * r * 0.866];
      const col = C[(c + i * 2) % 3];
      out.push(<polygon key={`${c}-${i}`} points={pts([0, 60, 120, 180, 240, 300].map((a) => polar(o, r, a)))} fill={col} fillOpacity={0.4} stroke={col} strokeWidth={2} />);
    }
  return <Fig caption="Regular hexagons tile a surface with no gaps"><Svg h={270} label="Hexagon tiling">{out}</Svg></Fig>;
}

// ---------- numbers ----------

function NumberLineFig({ d }: { d: DiagramSpec }) {
  const start = d.start, step = d.step, jumps = d.jumps, end = start + step * jumps;
  let lo = Math.min(start, end, 0) - 1, hi = Math.max(start, end, 0) + 1;
  if (!jumps) { lo = -6; hi = 6; }
  while (hi - lo < 10) { lo--; if (hi - lo < 10) hi++; }
  const X = (n: number) => 30 + ((n - lo) / (hi - lo)) * 500, y = 150;
  const every = hi - lo > 26 ? 5 : hi - lo > 16 ? 2 : 1;
  // Always label where the jump starts and ends, and drop neighbours that would collide.
  const ends = jumps > 0 ? [start, end] : [];
  const labelled = (n: number) => ends.includes(n) || (n % every === 0 && ends.every((e) => Math.abs(e - n) >= every));
  const ticks = Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
  const arcs = Array.from({ length: jumps }, (_, i) => {
    const a = X(start + i * step), b = X(start + (i + 1) * step), hgt = Math.min(90, 30 + Math.abs(b - a) * 0.3);
    const dir = b > a ? 1 : -1;
    return (
      <g key={i}>
        <path d={`M ${a} ${y - 8} Q ${(a + b) / 2} ${y - 8 - hgt * 1.6} ${b} ${y - 10}`} fill="none" stroke={C[0]} strokeWidth={3.5} />
        <polygon points={`${b},${y - 6} ${b - dir * 13},${y - 14} ${b - dir * 2},${y - 22}`} fill={C[0]} />
        {jumps === 1 && <T x={(a + b) / 2} y={y - 26 - hgt * 0.8} c={C[0]} b>{step > 0 ? `+${step}` : `−${-step}`}</T>}
      </g>
    );
  });
  return (
    <Fig caption={jumps ? d.text : "Negative numbers are left of zero and positive numbers are right of zero"}>
      <Svg h={jumps ? 200 : 160} label={d.text || "Number line"}>
        <g transform={jumps ? "" : "translate(0,-40)"}>
          <L p={[15, y]} q={[545, y]} />
          {ticks.map((n) => (
            <g key={n}>
              <L p={[X(n), y - 7]} q={[X(n), y + 7]} w={n === 0 ? 4 : 2} />
              {labelled(n) && <T x={X(n)} y={y + 26} s={15} c={n < 0 ? C[2] : n > 0 ? C[1] : CHALK} b={n === 0}>{n}</T>}
            </g>
          ))}
          {jumps > 0 && <g>{arcs}<Dot p={[X(start), y]} c={CHALK} r={7} /><Dot p={[X(end), y]} c={C[0]} r={8} /></g>}
          {!jumps && <g><Arrow p={[X(0) - 20, y - 45]} q={[X(lo), y - 45]} c={C[2]} /><Arrow p={[X(0) + 20, y - 45]} q={[X(hi), y - 45]} c={C[1]} /><T x={140} y={y - 72} c={C[2]} b>negative</T><T x={420} y={y - 72} c={C[1]} b>positive</T><Dot p={[X(0), y]} r={7} /></g>}
        </g>
      </Svg>
    </Fig>
  );
}

function Signs({ d }: { d: DiagramSpec }) {
  const rows = [["+", "+", "+"], ["−", "−", "+"], ["+", "−", "−"], ["−", "+", "−"]];
  const chip = (x: number, y: number, s: string) => (
    <g><circle cx={x} cy={y} r={20} fill={s === "+" ? C[1] : C[2]} fillOpacity={0.25} stroke={s === "+" ? C[1] : C[2]} strokeWidth={2.5} /><T x={x} y={y + 1} s={26} b>{s}</T></g>
  );
  return (
    <Fig caption={d.text || "Same signs give a positive answer. Different signs give a negative answer."}>
      <Svg h={190} label="Sign rules">
        <T x={140} y={25} c={C[1]} b>Same signs</T><T x={420} y={25} c={C[2]} b>Different signs</T>
        {rows.map((r, i) => {
          const x = i < 2 ? 55 : 335, y = 80 + (i % 2) * 65;
          return <g key={i}>{chip(x, y, r[0])}<T x={x + 42} y={y} s={24}>{d.sign}</T>{chip(x + 84, y, r[1])}<T x={x + 126} y={y} s={24}>=</T>{chip(x + 170, y, r[2])}</g>;
        })}
      </Svg>
    </Fig>
  );
}

function Tree({ d }: { d: DiagramSpec }) {
  const f: number[] = d.factors, n = f.length - 1, dy = n > 4 ? 52 : 62;
  const dx = Math.min(70, 440 / (n + 1)), x0 = 280 - (dx * (n - 1)) / 2;
  let rest = d.n;
  const nodes: ReactNode[] = [];
  const leaf = (x: number, y: number, v: number, k: string) => <g key={k}><circle cx={x} cy={y} r={21} fill={C[0]} fillOpacity={0.25} stroke={C[0]} strokeWidth={3} /><T x={x} y={y + 1} c={C[0]} b>{v}</T></g>;
  for (let i = 0; i < n; i++) {
    const x = x0 + i * dx, y = 30 + i * dy;
    nodes.push(<g key={`l${i}`}><L p={[x - 8, y + 14]} q={[x - dx + 8, y + dy - 20]} c={DIM} w={2} /><L p={[x + 8, y + 14]} q={[x + dx - 8, y + dy - (i === n - 1 ? 20 : 14)]} c={DIM} w={2} /></g>);
    nodes.push(<T key={`t${i}`} x={x} y={y} s={22} b>{rest}</T>);
    nodes.push(leaf(x - dx, y + dy, f[i], `f${i}`));
    rest /= f[i];
    if (i === n - 1) nodes.push(leaf(x + dx, y + dy, rest, "last"));
  }
  return <Fig caption={`${d.n} = ${f.join(" × ")}`}><Svg h={n * dy + 65} label={`Factor tree of ${d.n}`}>{nodes}</Svg></Fig>;
}

function Common({ d }: { d: DiagramSpec }) {
  const [a, b]: number[][] = d.lists;
  const per = 9, rowsOf = (l: number[]) => Math.ceil(l.length / per);
  let y = 20;
  const blocks = [a, b].map((l, i) => {
    const other = i ? a : b, top = y;
    y += 40 + rowsOf(l) * 48 + 14;
    return (
      <g key={i}>
        <T x={30} y={top + 10} a="start" c={C[i + 1]} b>{d.mode === "hcf" ? "Factors" : "Multiples"} of {d.nums[i]}</T>
        {l.map((v, j) => {
          const x = 30 + (j % per) * 56, yy = top + 32 + Math.floor(j / per) * 48;
          const best = v === d.result, shared = other.includes(v);
          return <g key={v}><rect x={x} y={yy} width={50} height={38} rx={10} fill={best ? C[0] : shared ? "rgba(255,209,102,0.18)" : FILL} stroke={shared ? C[0] : DIM} strokeWidth={shared ? 2.5 : 1} /><T x={x + 25} y={yy + 20} c={best ? "#17324d" : shared ? C[0] : DIM} b={shared} s={v > 999 ? 14 : 17}>{v}</T></g>;
        })}
      </g>
    );
  });
  return <Fig caption={`${d.mode.toUpperCase()} of ${d.nums.join(" and ")} = ${d.result}`}><Svg h={y} label={`${d.mode.toUpperCase()} of ${d.nums.join(" and ")}`}>{blocks}</Svg></Fig>;
}

function Ladder({ d }: { d: DiagramSpec }) {
  const rows: { d: number; vals: number[] }[] = d.rows, k = d.nums.length, cw = 62, rh = 38;
  const x0 = 280 - (k * cw) / 2 + 20;
  const used = rows.filter((r) => r.d).map((r) => r.d);
  const rest = rows[rows.length - 1].vals.filter((v) => v > 1);
  const all = d.mode === "hcf" ? [...used, ...rest] : used;
  const head = d.mode === "prime" ? `${d.nums[0]} = ${d.result}` : `${d.mode.toUpperCase()} = ${all.join(" × ")} = ${d.result}`;
  return (
    <Fig caption={head}>
      <Svg h={rows.length * rh + 24} label="Common division method">
        {rows.map((r, i) => {
          const y = 14 + i * rh;
          return (
            <g key={i}>
              {r.d > 0 && <g><T x={x0 - 24} y={y + rh / 2} c={C[0]} b s={20}>{r.d}</T><polyline points={`${x0},${y} ${x0},${y + rh} ${x0 + k * cw},${y + rh}`} fill="none" stroke={DIM} strokeWidth={2} /></g>}
              {r.vals.map((v, j) => <T key={j} x={x0 + cw * j + cw / 2} y={y + rh / 2} s={20} c={r.d && v % r.d ? DIM : CHALK}>{v}</T>)}
            </g>
          );
        })}
      </Svg>
    </Fig>
  );
}

function Relation({ d }: { d: DiagramSpec }) {
  const box = (x: number, y: number, t: string, v: number, c: string) => <g><rect x={x - 70} y={y - 32} width={140} height={64} rx={14} fill={c} fillOpacity={0.18} stroke={c} strokeWidth={2.5} /><T x={x} y={y - 12} s={15} c={c}>{t}</T><T x={x} y={y + 13} s={24} b>{v}</T></g>;
  return (
    <Fig caption="Product of the two numbers = HCF × LCM">
      <Svg h={250} label="Relation between HCF and LCM">
        {box(110, 50, "First number", d.a, C[1])}<T x={215} y={50} s={28}>×</T>{box(320, 50, "Second number", d.b, C[1])}<T x={415} y={50} s={28}>=</T><T x={485} y={50} s={28} c={C[0]} b>{d.a * d.b}</T>
        <T x={485} y={125} s={32} c={C[0]}>=</T>
        {box(110, 200, "HCF", d.hcf, C[2])}<T x={215} y={200} s={28}>×</T>{box(320, 200, "LCM", d.lcm, C[2])}<T x={415} y={200} s={28}>=</T><T x={485} y={200} s={28} c={C[0]} b>{d.hcf * d.lcm}</T>
      </Svg>
    </Fig>
  );
}

function Shift({ d }: { d: DiagramSpec }) {
  const [w0, f0 = ""] = String(d.a).split(".");
  const right = d.sign === "×", n = d.places;
  let whole = w0, frac = f0;
  const lead = !right && whole.length <= n ? n - whole.length + 1 : 0;
  const trail = right && frac.length < n ? n - frac.length : 0;
  whole = "0".repeat(lead) + whole; frac = frac + "0".repeat(trail);
  const digits = (whole + frac).split(""), from = whole.length, to = right ? from + n : from - n;
  const cw = Math.min(52, 480 / digits.length), x0 = 280 - (cw * digits.length) / 2, X = (i: number) => x0 + i * cw;
  return (
    <Fig caption={`The decimal point moves ${n} place${n > 1 ? "s" : ""} to the ${right ? "right" : "left"}.`}>
      <Svg h={200} label="Moving the decimal point">
        {digits.map((g, i) => <g key={i}><rect x={X(i) + 6} y={80} width={cw - 12} height={56} rx={8} fill={FILL} /><T x={X(i) + cw / 2} y={109} s={30} b c={i < lead || i >= digits.length - trail ? DIM : CHALK}>{g}</T></g>)}
        <Dot p={[X(from), 130]} c={DIM} r={6} /><Dot p={[X(to), 130]} c={C[0]} r={8} />
        {Array.from({ length: n }, (_, i) => {
          const a = X(right ? from + i : from - i), b = X(right ? from + i + 1 : from - i - 1);
          return <g key={i}><path d={`M ${a} 76 Q ${(a + b) / 2} 30 ${b} 72`} fill="none" stroke={C[0]} strokeWidth={3} /><polygon points={`${b},78 ${b - 7},64 ${b + 7},64`} fill={C[0]} /></g>;
        })}
        <T x={280} y={172} s={24} b>{d.a} {d.sign} {d.b} = <tspan fill={C[0]}>{d.c}</tspan></T>
      </Svg>
    </Fig>
  );
}

function DecimalMul({ d }: { d: DiagramSpec }) {
  const pl = (n: number) => `${n} place${n === 1 ? "" : "s"}`;
  return (
    <Fig caption="Multiply as whole numbers, then count the decimal places">
      <Svg h={240} label="Multiplying decimals">
        <T x={170} y={40} s={30} b c={C[1]}>{d.a}</T><T x={280} y={40} s={28}>×</T><T x={390} y={40} s={30} b c={C[2]}>{d.b}</T>
        <T x={170} y={78} s={16} c={C[1]}>{pl(d.pa)}</T><T x={280} y={78} s={18}>+</T><T x={390} y={78} s={16} c={C[2]}>{pl(d.pb)}</T>
        <Arrow p={[280, 98]} q={[280, 128]} c={DIM} />
        <rect x={110} y={136} width={340} height={44} rx={12} fill={FILL} /><T x={280} y={159} s={24}>{d.whole}</T>
        <T x={280} y={214} s={26} b c={C[0]}>{d.c} <tspan fontSize={17} fill={DIM}>({pl(d.pa + d.pb)})</tspan></T>
      </Svg>
    </Fig>
  );
}

function DecimalDiv({ d }: { d: DiagramSpec }) {
  if (d.scale === 1) {
    const [w, f = ""] = String(d.a).split(".");
    const [qw, qf = ""] = String(d.c).split(".");
    const len = Math.max(f.length, qf.length), wl = Math.max(w.length, qw.length);
    const top = qw.padStart(wl, " ") + "." + qf.padEnd(len, " "), bot = w.padStart(wl, " ") + "." + f.padEnd(len, "0");
    const cw = Math.min(36, 340 / top.length), x0 = 300 - (cw * top.length) / 2;
    const row = (s: string, y: number, c: string) => s.split("").map((ch, i) => <T key={i} x={x0 + i * cw + cw / 2} y={y} s={28} b c={ch === "." ? C[0] : c}>{ch}</T>);
    return (
      <Fig caption="Put the decimal point of the answer straight above the decimal point">
        <Svg h={190} label="Dividing a decimal">
          {row(top, 50, C[1])}{row(bot, 130, CHALK)}
          <path d={`M ${x0 - 10} 160 Q ${x0 + 4} 130 ${x0 - 10} 100 L ${x0 + cw * top.length + 10} 100`} fill="none" stroke={CHALK} strokeWidth={3} />
          <T x={x0 - 22} y={130} s={28} a="end" b>{d.b}</T>
          <Arrow p={[x0 + wl * cw + cw / 2, 112]} q={[x0 + wl * cw + cw / 2, 70]} c={C[0]} w={2.5} />
        </Svg>
      </Fig>
    );
  }
  return (
    <Fig caption={`Multiply both numbers by ${d.scale} so the divisor is a whole number`}>
      <Svg h={250} label="Dividing by a decimal">
        <T x={180} y={40} s={30} b>{d.a}</T><T x={280} y={40} s={28}>÷</T><T x={380} y={40} s={30} b c={C[2]}>{d.b}</T>
        <Arrow p={[180, 66]} q={[180, 118]} c={C[1]} /><Arrow p={[380, 66]} q={[380, 118]} c={C[1]} />
        <T x={165} y={92} a="end" c={C[1]} b>× {d.scale}</T><T x={395} y={92} a="start" c={C[1]} b>× {d.scale}</T>
        <T x={180} y={145} s={30} b>{d.a2}</T><T x={280} y={145} s={28}>÷</T><T x={380} y={145} s={30} b c={C[1]}>{d.b2}</T>
        <T x={280} y={215} s={30} b c={C[0]}>= {d.c}</T>
      </Svg>
    </Fig>
  );
}

function Stats({ d }: { d: DiagramSpec }) {
  const raw: number[] = d.nums;
  const nums = d.mode === "median" || d.mode === "mode" ? [...raw].sort((a, b) => a - b) : raw;
  const n = nums.length, max = Math.max(...nums), base = 230, H = 170;
  const cw = Math.min(80, 420 / n), x0 = 250 - (cw * n) / 2, Y = (v: number) => base - (v / max) * H;
  const isMid = (i: number) => (n % 2 ? i === (n - 1) / 2 : i === n / 2 || i === n / 2 - 1);
  const min = Math.min(...nums);
  const color = (v: number, i: number) => d.mode === "median" ? (isMid(i) ? C[0] : DIM) : d.mode === "mode" ? (v === d.value ? C[0] : DIM) : d.mode === "range" ? (v === max ? C[0] : v === min ? C[2] : DIM) : C[1];
  const sum = nums.reduce((a, b) => a + b, 0);
  const cap = d.mode === "mean" ? `Mean = ${sum} ÷ ${n} = ${d.label}` : d.mode === "median" ? `Arranged in order, the median is ${d.label}` : d.mode === "mode" ? `The mode is ${d.label}, the value that appears most often` : `Range = ${max} − ${min} = ${d.label}`;
  return (
    <Fig caption={cap}>
      <Svg h={270} label={cap}>
        {nums.map((v, i) => <g key={i}><rect x={x0 + i * cw + 6} y={Y(v)} width={cw - 12} height={base - Y(v)} rx={5} fill={color(v, i)} fillOpacity={0.6} stroke={color(v, i)} strokeWidth={2} /><T x={x0 + i * cw + cw / 2} y={base + 20} s={n > 8 ? 15 : 18} b c={color(v, i) === DIM ? CHALK : color(v, i)}>{v}</T></g>)}
        <L p={[x0 - 10, base]} q={[x0 + cw * n + 10, base]} w={2} />
        {d.mode === "mean" && <g><L p={[x0 - 15, Y(d.value)]} q={[x0 + cw * n + 15, Y(d.value)]} c={C[0]} w={3.5} dash="10 7" /><rect x={x0 + cw * n + 8} y={Y(d.value) - 15} width={62} height={30} rx={8} fill={C[0]} /><T x={x0 + cw * n + 39} y={Y(d.value) + 1} c="#17324d" b s={16}>{d.label}</T></g>}
        {d.mode === "range" && <g><L p={[x0 - 10, Y(max)]} q={[x0 + cw * n + 25, Y(max)]} c={C[0]} w={1.5} dash="5 6" /><L p={[x0 - 10, Y(min)]} q={[x0 + cw * n + 25, Y(min)]} c={C[2]} w={1.5} dash="5 6" /><Arrow p={[x0 + cw * n + 25, (Y(max) + Y(min)) / 2]} q={[x0 + cw * n + 25, Y(max)]} c={C[0]} /><Arrow p={[x0 + cw * n + 25, (Y(max) + Y(min)) / 2]} q={[x0 + cw * n + 25, Y(min)]} c={C[0]} /></g>}
      </Svg>
    </Fig>
  );
}

function Bars({ d }: { d: DiagramSpec }) {
  const data: [string, number, number][] = [["Cricket", 8, 6], ["Football", 5, 7], ["Chess", 3, 4], ["Hockey", 6, 5]];
  const base = 240, Y = (v: number) => base - v * 20;
  return (
    <Fig caption={d.double ? "Sample graph: students who like each game. Two bars side by side compare two groups." : "Sample bar graph"}>
      <Svg h={290} label="Sample bar graph">
        {[0, 2, 4, 6, 8, 10].map((v) => <g key={v}><L p={[60, Y(v)]} q={[530, Y(v)]} c={DIM} w={v ? 0.7 : 2.5} /><T x={48} y={Y(v)} a="end" s={14} c={DIM}>{v}</T></g>)}
        <L p={[60, base]} q={[60, Y(10)]} w={2.5} />
        {data.map(([name, a, b], i) => {
          const x = 120 + i * 115;
          return <g key={name}><rect x={d.double ? x - 34 : x - 22} y={Y(a)} width={d.double ? 33 : 44} height={base - Y(a)} fill={C[1]} />{d.double && <rect x={x + 1} y={Y(b)} width={33} height={base - Y(b)} fill={C[0]} />}<T x={x} y={base + 22} s={16}>{name}</T></g>;
        })}
        {d.double && <g><rect x={150} y={8} width={18} height={18} fill={C[1]} /><T x={176} y={18} a="start" s={16}>Class 7A</T><rect x={300} y={8} width={18} height={18} fill={C[0]} /><T x={326} y={18} a="start" s={16}>Class 7B</T></g>}
      </Svg>
    </Fig>
  );
}

function Balance({ d }: { d: DiagramSpec }) {
  const wide = Math.max(String(d.left).length, String(d.right).length) > 10, hw = wide ? 112 : 85, off = wide ? 150 : 140;
  const pan = (x: number, t: string, c: string) => {
    const s = Math.min(28, Math.max(12, ((hw * 2 - 16) * 1.75) / Math.max(t.length, 1)));
    return (
      <g>
        <L p={[x, 150]} q={[x, 128]} c={DIM} w={4} />
        <path d={`M ${x - hw - 8} 112 L ${x + hw + 8} 112 Q ${x} 150 ${x - hw - 8} 112 Z`} fill={DIM} fillOpacity={0.5} stroke={CHALK} strokeWidth={2} />
        <rect x={x - hw} y={52} width={hw * 2} height={58} rx={12} fill={c} fillOpacity={0.22} stroke={c} strokeWidth={3} />
        <T x={x} y={82} s={s} b>{t}</T>
      </g>
    );
  };
  const cap = d.step ? `Moving across changes the sign: ${d.step}` : d.move ? "When a term crosses to the other side, its sign changes" : "Both sides of an equation stay balanced";
  return (
    <Fig caption={d.result ? `${cap}. Here ${d.result}.` : cap}>
      <Svg h={270} label={`Balance scale with ${d.left} equal to ${d.right}`}>
        <polygon points="280,150 240,250 320,250" fill={FILL} stroke={CHALK} strokeWidth={3} strokeLinejoin="round" />
        <L p={[270 - off, 150]} q={[290 + off, 150]} w={6} />
        {pan(280 - off, d.left, C[1])}{pan(280 + off, d.right, C[0])}
        <T x={280} y={82} s={wide ? 28 : 36} b>=</T>
        {d.move && <g><path d="M 180 44 Q 280 -6 380 42" fill="none" stroke={C[2]} strokeWidth={3} strokeDasharray="7 6" /><polygon points="386,48 370,44 380,32" fill={C[2]} />{!d.step && <T x={430} y={205} c={C[2]} b s={20}>+ ⇄ −</T>}</g>}
      </Svg>
    </Fig>
  );
}

const KINDS: Record<string, ComponentType<{ d: DiagramSpec }>> = {
  triangles: Triangles, shapes: Shapes, segments: Segments, angles: Angles, rectangles: Rectangles, circles: Circles,
  perpendicular: Perpendicular, bisector: Bisector, copy_angle: CopyAngle, angle_bisector: AngleBisector,
  construct_angle: ConstructAngle, parallel: Parallel, tiles: Tiles, hexagons: Hexagons,
  numberline: NumberLineFig, signs: Signs, tree: Tree, common: Common, ladder: Ladder, relation: Relation,
  shift: Shift, decimal_mul: DecimalMul, decimal_div: DecimalDiv, stats: Stats, bars: Bars, balance: Balance
};

// A drawing that fails must never take the lesson down with it.
class Safe extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? null : this.props.children; }
}

export default function Diagram({ spec }: { spec: DiagramSpec }) {
  const Kind = Object.prototype.hasOwnProperty.call(KINDS, spec.kind) ? KINDS[spec.kind] : null;
  return Kind ? <Safe key={JSON.stringify(spec)}><Kind d={spec} /></Safe> : null;
}
