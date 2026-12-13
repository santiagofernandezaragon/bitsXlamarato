/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ['"Atkinson Next"', "system-ui", "sans-serif"] },
      // Carmí i grisos trets del logo de l'Hospital de Bellvitge. Els gràfics fan servir src/theme.ts:
      // si canvies un color aquí, canvia'l també allà.
      colors: {
        carmi: { DEFAULT: "#88000B", fosc: "#640008", clar: "#F9EFF0" },
        tinta: "#2B2C2E",
        gris: "#626365",
        linia: "#D5D6D8",
        boira: "#F5F5F6",
        // Només per a l'estat clínic i els avisos, mai per a botons o marca
        verd: { DEFAULT: "#2B7A4B", llum: "#3DB56F", clar: "#EDF6F0" },
        ambre: { DEFAULT: "#E09A00", fosc: "#855600", clar: "#FFF6E0" },
        alarma: { DEFAULT: "#F0391F", fosc: "#BF2410", clar: "#FFF0ED" },
      },
    },
  },
  plugins: [],
};
