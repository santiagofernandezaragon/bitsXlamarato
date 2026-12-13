/** Cada color és una variable de src/index.css: allà hi ha els valors normals i els d'alt contrast. */
const c = (nom) => `rgb(var(--${nom}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ['"Atkinson Next"', "system-ui", "sans-serif"] },
      colors: {
        carmi: { DEFAULT: c("carmi"), fosc: c("carmi-fosc"), clar: c("carmi-clar") },
        tinta: c("tinta"),
        gris: c("gris"),
        linia: c("linia"),
        boira: c("boira"),
        // Només per a l'estat clínic i els avisos, mai per a botons o marca
        verd: { DEFAULT: c("verd"), llum: c("verd-llum"), clar: c("verd-clar") },
        ambre: { DEFAULT: c("ambre"), fosc: c("ambre-fosc"), clar: c("ambre-clar") },
        alarma: { DEFAULT: c("alarma"), fosc: c("alarma-fosc"), clar: c("alarma-clar") },
      },
    },
  },
  plugins: [],
};
