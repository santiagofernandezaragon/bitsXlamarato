/** Colors dels gràfics: variables de src/index.css. Carmí = nutrició/PEG; blau = respiració/VNI. */
const c = (nom: string) => `rgb(var(--${nom}))`;
export const COLOR = {
  peg: c("carmi"),
  vni: c("vni"),
  baixa: c("baixa"),   // el que resta risc
  graella: c("graella"),
  eix: c("gris"),
  fons: c("boira"),
};
