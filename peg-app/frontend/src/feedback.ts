/** Tipus d'error d'una predicció: valor que desa el backend -> text que es mostra. */
export const ERROR_TEXT: Record<string, string> = {
  sobreprediccio: "Prediu massa risc",
  infraprediccio: "Prediu massa poc risc",
  moment_equivocat: "El moment no és correcte",
  dades_incorrectes: "Les dades són incorrectes",
};
