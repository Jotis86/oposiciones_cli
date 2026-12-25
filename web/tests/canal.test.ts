// Enlace al canal de Telegram: solo si hay una dirección válida, y solo como enlace.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { CANAL, enlaceCanal } from "../src/lib/canal";

const SRC = join(import.meta.dirname, "../src");
const fuentes = (readdirSync(SRC, { recursive: true }) as string[])
  .filter((f) => /\.(astro|ts|css)$/.test(f) && !/ \d+\.\w+$/.test(f))
  .map((f) => [f, readFileSync(join(SRC, f), "utf8")] as const);

afterEach(() => vi.restoreAllMocks());

it("sin dirección no hay canal", () => {
  expect(CANAL).toBe("");
  for (const vacia of [undefined, "", "  "]) expect(enlaceCanal(vacia)).toBe("");
});

it("vale la dirección de un canal, público o por invitación", () => {
  for (const buena of ["https://t.me/ejemplo", "https://t.me/+AbCdEf123456_-x"]) expect(enlaceCanal(` ${buena}\n`)).toBe(buena);
});

it("una errata no se publica, y se avisa", () => {
  const aviso = vi.spyOn(console, "warn").mockImplementation(() => {});
  const malas = ["@ejemplo", "t.me/ejemplo", "http://t.me/ejemplo", "https://t.me/", "https://t.me.malo.es/ejemplo", "javascript:alert(1)", "-1001234567890"];
  for (const mala of malas) expect(enlaceCanal(mala)).toBe("");
  expect(aviso).toHaveBeenCalledTimes(malas.length);
});

it("la dirección sale de un solo sitio y no se carga nada de Telegram", () => {
  const con = (patron: RegExp) => fuentes.filter(([, texto]) => patron.test(texto)).map(([f]) => f);
  expect(con(/t\.me\b|TELEGRAM_ENLACE/)).toEqual([join("lib", "canal.ts")]);
  expect(con(/telegram\.org|telegram-widget/)).toEqual([]);
});

it("no promete avisos personalizados", () => {
  const usos = fuentes.flatMap(([f, texto]) => [...texto.matchAll(/<Canal [^>]*(?:=> [^>]*)?\/>/g)].map((m) => [f, m[0]]));
  expect(usos.map(([f]) => f).sort()).toEqual(["pages/404.astro", "pages/buscar/index.astro", "pages/convocatoria/[ref].astro", "pages/index.astro"]);
  for (const [, uso] of usos) {
    // Cortos: cada uno cabe en una línea a 360 px.
    for (const campo of ["titulo", "frase"]) expect(new RegExp(`${campo}="([^"]+)"`).exec(uso)![1].length).toBeLessThanOrEqual(40);
    expect(uso).not.toMatch(/avis|alerta|para ti|a tu medida/i);
  }
});
