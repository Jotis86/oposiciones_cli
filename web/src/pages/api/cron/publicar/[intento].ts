// La llaman los horarios de vercel.json. Se ejecuta como función y exige CRON_SECRET.
import type { APIRoute } from "astro";
import { lanzar } from "../../../../lib/lanzador";

export const prerender = false;

// process.env y no import.meta.env: así los valores se leen al ejecutar y no quedan escritos en el paquete.
export const GET: APIRoute = ({ request, params }) =>
  lanzar(request, params.intento, { CRON_SECRET: process.env.CRON_SECRET, GITHUB_LANZADOR_TOKEN: process.env.GITHUB_LANZADOR_TOKEN });
