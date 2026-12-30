import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type BookPageInfo = { chapterId: string; page: number; pages: number[] };

export default function BookPage({ info }: { info: BookPageInfo }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(info.page);
  const [zoom, setZoom] = useState(false);
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  const closeRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const index = Math.max(0, info.pages.indexOf(page));

  function go(n: number) {
    if (n === page) return;
    setState("loading");
    setPage(n);
    bodyRef.current?.scrollTo(0, 0);
  }
  const prev = () => index > 0 && go(info.pages[index - 1]);
  const next = () => index < info.pages.length - 1 && go(info.pages[index + 1]);
  function close() {
    setOpen(false);
    openerRef.current?.focus();
  }

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      else if (e.key === "ArrowLeft") prev();
      else if (e.key === "ArrowRight") next();
    };
    window.addEventListener("keydown", onKey);
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = before;
    };
  });

  useEffect(() => {
    if (open) closeRef.current?.focus();
  }, [open]);

  return (
    <>
      <button ref={openerRef} className="book-btn" onClick={() => { go(info.page); setZoom(false); setOpen(true); }}>
        See the book page
      </button>
      {open && createPortal(
        <div className="book-overlay" role="dialog" aria-modal="true" aria-label="Book page" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
          <div className="book-viewer">
            <div className="book-bar">
              <button className="secondary" onClick={prev} disabled={index === 0} aria-label="Previous page">←</button>
              <span>Chapter page {index + 1} of {info.pages.length}</span>
              <button className="secondary" onClick={next} disabled={index === info.pages.length - 1} aria-label="Next page">→</button>
              {page !== info.page && <button className="secondary" onClick={() => go(info.page)}>Back to lesson</button>}
              <span className="grow" />
              <button className="secondary" onClick={() => setZoom(!zoom)}>{zoom ? "Zoom out" : "Zoom in"}</button>
              <button ref={closeRef} onClick={close}>Close</button>
            </div>
            <div className="book-body" ref={bodyRef}>
              {state === "loading" && <p className="muted">Opening the page…</p>}
              {state === "error" && <p className="error">This page could not be opened.</p>}
              <img
                key={page}
                className={zoom ? "zoomed" : ""}
                style={{ display: state === "ok" ? "block" : "none" }}
                src={`/api/chapters/${encodeURIComponent(info.chapterId)}/pages/${page}`}
                alt={`Textbook page ${index + 1} of this chapter`}
                onLoad={() => setState("ok")}
                onError={() => setState("error")}
                onClick={() => setZoom(!zoom)}
              />
            </div>
          </div>
        </div>,
        document.body
      )}
    </>
  );
}
