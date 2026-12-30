import { ReactNode } from "react";
import katex from "katex";
import Diagram, { DiagramSpec } from "./Diagram";

type Op = { op: string; kind?: string; text?: string; min?: number; max?: number; highlight?: number; num?: number; den?: number };

export default function Board({ ops, reveal, children }: { ops: Op[]; reveal: number; children?: ReactNode }) {
  const all = ops || [];
  const shown = all.some((op) => op.op === "diagram") ? all : all.slice(0, Math.max(reveal, 1));
  return (
    <div className="board">
      <div aria-live="polite">
      {shown.length === 0 && <p className="board-text">Class board</p>}
      {shown.map((op, i) => {
        if (op.op === "diagram" && op.kind) return <Diagram key={i} spec={op as DiagramSpec} />;
        if (op.op === "number_line") return <NumberLine key={i} min={op.min ?? -10} max={op.max ?? 10} highlight={op.highlight ?? 0} />;
        if (op.op === "show_math" && op.text) {
          return <div key={i} className="board-math" dangerouslySetInnerHTML={{ __html: katex.renderToString(op.text, { throwOnError: false }) }} />;
        }
        if (op.op === "fraction") return <div key={i} className="fraction">{op.num}/{op.den}</div>;
        return <p key={i} className="board-text">{op.text}</p>;
      })}
      </div>
      {children}
    </div>
  );
}

function NumberLine({ min, max, highlight }: { min: number; max: number; highlight: number }) {
  const ticks = [];
  for (let n = min; n <= max; n++) ticks.push(n);
  return (
    <div className="number-line" role="img" aria-label={`Number line highlighting ${highlight}`}>
      <div className="nl-track" />
      {ticks.map((n) => (
        <div key={n} className={`nl-tick ${n === highlight ? "on" : ""}`} style={{ left: `${((n - min) / (max - min || 1)) * 100}%` }}>
          <span>{n}</span>
        </div>
      ))}
    </div>
  );
}
