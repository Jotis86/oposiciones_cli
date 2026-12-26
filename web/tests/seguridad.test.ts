// Enlaces de las fichas, cabeceras y acciones de GitHub.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { enlaceWeb } from "../src/lib/formato";

const RAIZ = join(import.meta.dirname, "../..");
const FLUJOS = join(RAIZ, ".github/workflows");
const flujos = readdirSync(FLUJOS).filter((f) => /^[\w-]+\.yml$/.test(f)).map((f) => readFileSync(join(FLUJOS, f), "utf8"));

it("solo se enlazan direcciones http y https", () => {
  for (const buena of ["https://www.boe.es/a?b=1#c", "http://bop.dipucadiz.es/", "HTTPS://EJEMPLO.ES"]) expect(enlaceWeb(buena)).toBe(buena);
  for (const mala of [null, undefined, "", "www.ejemplo.es", "javascript:alert(1)", " javascript:alert(1)", "data:text/html,x", "//ejemplo.es", "https://", "https:ejemplo.es"]) {
    expect(enlaceWeb(mala)).toBeUndefined();
  }
});

it("en la ficha, toda dirección que viene de los datos pasa por enlaceWeb", () => {
  const ficha = readFileSync(join(RAIZ, "web/src/pages/convocatoria/[ref].astro"), "utf8");
  const hrefs = [...ficha.matchAll(/href=\{([^}]*)\}/g)].map((m) => m[1]);
  expect(hrefs).toEqual(["oficial", "enlaceBases", "v", "enlaceWeb(d.mas_informacion)", "enlaceWeb(origenDato.url)"]);
});

it("cabeceras en todas las páginas", () => {
  const { headers } = JSON.parse(readFileSync(join(RAIZ, "web/vercel.json"), "utf8"));
  const todas = headers.find((h: { source: string }) => h.source === "/(.*)").headers;
  expect(Object.fromEntries(todas.map((h: { key: string; value: string }) => [h.key, h.value]))).toEqual({
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
  });
});

it("las acciones van fijadas por commit y ningún secreto se escribe dentro de una orden", () => {
  for (const flujo of flujos) {
    const usos = [...flujo.matchAll(/uses: (.*)/g)].map((m) => m[1]);
    for (const uso of usos) expect(uso).toMatch(/^[\w./-]+@[0-9a-f]{40} # v\d/);
    for (const linea of flujo.split("\n").filter((l) => l.includes("${{ secrets."))) expect(linea).toMatch(/^\s+[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}$/);
  }
});
