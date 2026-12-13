import type { ReactNode } from "react";
import { BotoVisualitzacio } from "../visualitzacio";

/** Marc de les pantalles d'entrada i registre: carmí a un costat, formulari en blanc a l'altre. */
export default function Entrada({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen md:grid md:grid-cols-[5fr_6fr]">
      <header className="flex flex-col justify-between gap-6 bg-carmi px-6 py-8 text-white md:p-12">
        <div className="sobre-carmi flex items-center justify-between gap-4">
          <p className="text-xl font-bold">PEG-ALS</p>
          <BotoVisualitzacio className="btn-barra" />
        </div>
        <p className="max-w-md text-2xl font-bold leading-snug tracking-tight md:text-4xl md:leading-tight">
          Menjar i respirar amb seguretat, decidint a temps.
        </p>
        <p className="hidden max-w-sm md:block">
          Seguiment de l'ELA per preparar la gastrostomia i la ventilació abans que siguin urgents.
        </p>
      </header>
      <main className="flex items-center px-6 py-10 md:p-12">
        <div className="w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
