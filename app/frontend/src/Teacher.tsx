type Props = { speaking: boolean; listening: boolean; reducedMotion: boolean };

export default function Teacher({ speaking, listening, reducedMotion }: Props) {
  return (
    <svg className={`teacher ${speaking ? "speaking" : ""} ${listening ? "listening" : ""}`} viewBox="0 0 220 280" role="img" aria-label="Classroom teacher">
      <rect x="20" y="210" width="180" height="50" rx="16" fill="#d9efe4" />
      <circle cx="110" cy="78" r="42" fill="#f1c7a1" />
      <path d="M68 78c8-38 76-38 84 0" fill="#2b2b2b" />
      <circle className="eye left" cx="96" cy="78" r="4" fill="#222" />
      <circle className="eye right" cx="124" cy="78" r="4" fill="#222" />
      <ellipse className="mouth" cx="110" cy="98" rx={speaking ? 10 : 7} ry={speaking ? 7 : 3} fill="#8a3b3b" />
      <path d="M70 130c10 40 70 40 80 0" fill="#f7f1e3" />
      <rect x="78" y="128" width="64" height="70" rx="12" fill="#3d7a62" />
      <path d="M78 150h64" stroke="#f0d27a" strokeWidth="6" />
      {listening && <circle cx="168" cy="70" r="10" fill="#e07a3d" />}
      {!reducedMotion && speaking && <circle cx="150" cy="96" r="3" fill="#3d7a62" />}
    </svg>
  );
}
