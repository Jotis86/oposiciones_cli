// Lanzador de Vercel: sin red.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { INTENTOS, lanzar } from "../src/lib/lanzador";

const SECRETO = "secreto-de-prueba-1234";
const TOKEN = "github_pat_DE_PRUEBA";
const ENTORNO = { CRON_SECRET: SECRETO, GITHUB_LANZADOR_TOKEN: TOKEN };
const AHORA = new Date("2026-12-28T07:35:00Z");
const pedida = (autorizacion?: string) =>
  new Request("https://ejemplo.es/api/cron/publicar/primero", { headers: autorizacion ? { authorization: autorizacion } : {} });
const buena = pedida(`Bearer ${SECRETO}`);

let registro: string[];
beforeEach(() => {
  registro = [];
  for (const nivel of ["log", "warn", "error"] as const) vi.spyOn(console, nivel).mockImplementation((...a) => void registro.push(a.map(String).join(" ")));
});
afterEach(() => vi.restoreAllMocks());

const github = (estado: number, cabeceras = {}) => vi.fn(async () => new Response(estado === 204 ? null : `eco ${TOKEN}`, { status: estado, headers: cabeceras }));

async function sinSecretos(r: Response) {
  const todo = `${await r.clone().text()} ${JSON.stringify([...r.headers])} ${registro.join("\n")}`;
  expect(todo).not.toContain(TOKEN);
  expect(todo).not.toContain(SECRETO);
}

test("lanza web.yml en main y nada más", async () => {
  const pedir = github(204);
  const r = await lanzar(buena, "ultimo", ENTORNO, pedir, AHORA);
  expect(r.status).toBe(200);
  expect(r.headers.get("cache-control")).toBe("no-store");
  expect(pedir).toHaveBeenCalledTimes(1);
  const [url, opciones] = pedir.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("https://api.github.com/repos/Jotis86/oposiciones_cli/actions/workflows/web.yml/dispatches");
  expect(opciones.method).toBe("POST");
  expect(opciones.redirect).toBe("manual");
  expect(JSON.parse(String(opciones.body))).toEqual({ ref: "main", inputs: { programado: "ultimo" } });
  await sinSecretos(r);
});

test.each([undefined, "Bearer ", "Bearer otro-secreto-cualquiera", SECRETO, `bearer ${SECRETO}`, `Bearer ${SECRETO}x`])("rechaza a quien no es Vercel: %s", async (cabecera) => {
  const pedir = github(204);
  const r = await lanzar(pedida(cabecera), "primero", ENTORNO, pedir);
  expect(r.status).toBe(401);
  expect(pedir).not.toHaveBeenCalled();
});

test.each([undefined, "", "corto"])("sin un CRON_SECRET válido no entra nadie: %s", async (secreto) => {
  const pedir = github(204);
  for (const cabecera of [undefined, "Bearer undefined", "Bearer ", `Bearer ${secreto}`])
    expect((await lanzar(pedida(cabecera), "primero", { ...ENTORNO, CRON_SECRET: secreto }, pedir)).status).toBe(401);
  expect(pedir).not.toHaveBeenCalled();
  expect(registro[0]).toContain("falta CRON_SECRET");
});

test("un intento que no existe no lanza nada", async () => {
  const pedir = github(204);
  expect((await lanzar(buena, "no", ENTORNO, pedir)).status).toBe(404);
  expect((await lanzar(buena, undefined, ENTORNO, pedir)).status).toBe(404);
  expect(pedir).not.toHaveBeenCalled();
});

test("sin token lo dice", async () => {
  const r = await lanzar(buena, "primero", { CRON_SECRET: SECRETO });
  expect(r.status).toBe(500);
  expect(registro.join()).toContain("falta GITHUB_LANZADOR_TOKEN");
});

test.each([[401, "ha caducado"], [403, "Actions: write"], [404, "Actions: write"], [422, "programado"], [307, "HTTP 307"], [500, "HTTP 500"]])("error claro si GitHub contesta %i", async (estado, texto) => {
  const pedir = github(estado as number);
  const r = await lanzar(buena, "primero", ENTORNO, pedir);
  expect(r.status).toBe(502);
  expect((await r.clone().json()).error).toContain(texto);
  expect(registro.join()).toContain(texto);
  expect(pedir).toHaveBeenCalledTimes(1);
  await sinSecretos(r);
});

test("si GitHub no contesta, no se reintenta ni se cuenta el error entero", async () => {
  const pedir = vi.fn(async () => { throw new TypeError(`fallo con Bearer ${TOKEN}`); });
  const r = await lanzar(buena, "primero", ENTORNO, pedir);
  expect(r.status).toBe(502);
  expect(registro.join()).toContain("TypeError");
  expect(pedir).toHaveBeenCalledTimes(1);
  await sinSecretos(r);
});

test("avisa cuando el token está a punto de caducar", async () => {
  const con = (dia: string) => lanzar(buena, "primero", ENTORNO, github(204, { "github-authentication-token-expiration": `${dia} 10:00:00 UTC` }), AHORA);
  await con("2027-03-01");
  expect(registro.join()).not.toContain("caduca");
  await con("2027-01-05");
  expect(registro.join()).toContain("caduca el 2027-01-05");
});

test("vercel.json, la ruta y el workflow van a la par", () => {
  const leer = (ruta: string) => readFileSync(new URL(ruta, import.meta.url), "utf8");
  const horarios = Object.values(JSON.parse(leer("../vercel.json")).schedules) as Record<string, string>[];
  expect(horarios.map((h) => h.path)).toEqual(INTENTOS.map((i) => `/api/cron/publicar/${i}`));
  for (const h of horarios) expect([h.timezone, h.requestMethod]).toEqual(["Europe/Madrid", "GET"]);
  expect(leer("../../.github/workflows/web.yml")).toContain(`options: ["no", ${INTENTOS.join(", ")}]`);
});
