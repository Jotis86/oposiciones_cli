// Lo que necesita la página de estudios para clasificar en el navegador: nada de lo que elige el
// visitante sale de su equipo. Campos sueltos de la ficha, sin textos de los anuncios.
import type { APIRoute } from "astro";
import { datos } from "../../lib/datos";
import { paraNavegador } from "../../lib/estudios-web";

export const GET: APIRoute = () => new Response(JSON.stringify(paraNavegador(datos())), { headers: { "Content-Type": "application/json; charset=utf-8" } });
