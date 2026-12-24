// La documentación no se queda vieja: mismos filtros que la API y mismas herramientas que el MCP.
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { expect, it } from "vitest";
import { FILTROS, lista } from "../src/lib/api";
import { FILTROS_DOC, HERRAMIENTAS_DOC, ejemplo } from "../src/lib/desarrolladores";
import { manejar } from "../src/lib/mcp/servidor";
import { HOY, conv, meta } from "./datos-prueba";

const datos = { meta, convocatorias: [conv({})] };
const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };

it("explica todos los filtros de la API y los ejemplos valen", () => {
  expect(Object.keys(FILTROS_DOC)).toEqual([...FILTROS]);
  for (const f of FILTROS) expect(() => lista(datos, new URLSearchParams({ [f]: FILTROS_DOC[f].ejemplo }), ctx)).not.toThrow();
});

it("explica todas las herramientas del MCP", async () => {
  const cliente = new Client({ name: "prueba", version: "1" });
  await cliente.connect(new StreamableHTTPClientTransport(new URL("https://ejemplo.test/mcp"), { fetch: (u, init) => manejar(new Request(u, init), datos) }));
  const { tools } = await cliente.listTools();
  expect(Object.keys(HERRAMIENTAS_DOC).sort()).toEqual(tools.map((t) => t.name).sort());
});

it("el ejemplo sale de los datos, también si no hay nada en Sevilla", () => {
  expect(ejemplo(datos, ctx)).toMatchObject({ consulta: "?provincia=sevilla", respuesta: { total: 1 } });
  expect(ejemplo({ meta, convocatorias: [conv({ provincia: "HUELVA" })] }, ctx)?.consulta).toBe("");
  expect(ejemplo({ meta, convocatorias: [] }, ctx)).toBeNull();
});
