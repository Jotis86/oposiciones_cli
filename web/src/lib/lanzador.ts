// Lanza el workflow que publica la web. Lo llaman los horarios de Vercel (vercel.json), porque los de GitHub
// llegan con horas de retraso. No decide si hay que publicar: eso lo hace scripts/decidir_publicacion.py.
// El token no sale en respuestas ni registros: de un fallo se cuenta el código o el tipo de error, nada más.
import { createHash, timingSafeEqual } from "node:crypto";

// Fijo: con esta dirección solo se puede lanzar web.yml en main.
const DESTINO = "https://api.github.com/repos/Jotis86/oposiciones_cli/actions/workflows/web.yml/dispatches";
export const INTENTOS = ["primero", "intermedio", "ultimo"] as const;
const DIAS_DE_AVISO = 14;

export interface Entorno {
  CRON_SECRET?: string;
  GITHUB_LANZADOR_TOKEN?: string;
}

const responder = (estado: number, cuerpo: Record<string, unknown>) =>
  new Response(JSON.stringify(cuerpo), {
    status: estado,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });

function fallo(estado: number, error: string): Response {
  console.error(`Lanzador: ${error}`);
  return responder(estado, { ok: false, error });
}

const resumen = (texto: string) => createHash("sha256").update(texto).digest();

/** Vercel manda «Authorization: Bearer CRON_SECRET» en las llamadas de sus horarios. */
function autorizada(request: Request, secreto: string | undefined): boolean {
  if (!secreto || secreto.length < 16) {
    console.error("Lanzador: falta CRON_SECRET o tiene menos de 16 caracteres");
    return false;
  }
  return timingSafeEqual(resumen(request.headers.get("authorization") ?? ""), resumen(`Bearer ${secreto}`));
}

function motivo(estado: number): string {
  if (estado === 401) return "GitHub rechaza el token: ha caducado, se ha revocado o está mal copiado. Crea otro y cambia GITHUB_LANZADOR_TOKEN";
  if (estado === 403 || estado === 404) return `GitHub no deja lanzar el workflow (HTTP ${estado}): el token necesita Actions: write en este repositorio, o se ha superado un límite`;
  if (estado === 422) return "GitHub no acepta el lanzamiento (HTTP 422): web.yml está desactivado o no tiene la opción «programado» en main";
  return `GitHub ha contestado HTTP ${estado}`;
}

/** Avisa en el registro cuando al token le quedan pocos días. */
function avisarCaducidad(cabecera: string | null, ahora: Date) {
  const dia = cabecera?.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
  if (!dia) return;
  const dias = Math.floor((Date.parse(`${dia}T00:00:00Z`) - ahora.getTime()) / 86400000);
  if (dias <= DIAS_DE_AVISO) console.warn(`Lanzador: el token de GitHub caduca el ${dia}`);
}

export async function lanzar(request: Request, intento: string | undefined, entorno: Entorno, pedir: typeof fetch = fetch, ahora = new Date()): Promise<Response> {
  if (!autorizada(request, entorno.CRON_SECRET)) return responder(401, { ok: false, error: "No autorizado" });
  if (!(INTENTOS as readonly string[]).includes(intento ?? "")) return fallo(404, "ese intento no existe");
  const token = entorno.GITHUB_LANZADOR_TOKEN?.trim();
  if (!token) return fallo(500, "falta GITHUB_LANZADOR_TOKEN");

  let respuesta: Response;
  try {
    respuesta = await pedir(DESTINO, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "User-Agent": "opositai-lanzador",
      },
      body: JSON.stringify({ ref: "main", inputs: { programado: intento } }),
      redirect: "manual", // no se lleva el token a otra dirección
      signal: AbortSignal.timeout(20_000),
    });
  } catch (error) {
    // Sin reintentar: puede que GitHub lo haya recibido.
    return fallo(502, `sin respuesta de GitHub (${error instanceof Error ? error.name : "error"})`);
  }
  if (!respuesta.ok) return fallo(502, motivo(respuesta.status));
  avisarCaducidad(respuesta.headers.get("github-authentication-token-expiration"), ahora);
  console.log(`Lanzador: web.yml lanzado en main (${intento})`);
  return responder(200, { ok: true, intento });
}
