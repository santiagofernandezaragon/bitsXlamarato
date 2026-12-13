import type { ReactNode } from "react";

export default function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 bg-tinta/60 flex items-center justify-center p-4 z-50" onClick={onClose}>
      <div className="max-h-full w-full max-w-md overflow-y-auto rounded-lg bg-white p-6" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-xl font-bold">{title}</h2>
          <button onClick={onClose} aria-label="Tancar" className="h-10 w-10 rounded text-xl text-gris hover:bg-boira hover:text-tinta">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}
