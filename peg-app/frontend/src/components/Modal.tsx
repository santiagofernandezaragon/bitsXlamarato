import { useEffect, useRef, type ReactNode } from "react";

/** Diàleg natiu: reté el focus, es tanca amb Esc i torna el focus on era. */
export default function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}
            onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
            className="m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-y-auto rounded-lg bg-white p-0 text-base text-tinta backdrop:bg-black/60">
      <div className="p-6">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-xl font-bold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Tancar" className="h-11 w-11 rounded text-xl text-gris hover:bg-boira hover:text-tinta">✕</button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
