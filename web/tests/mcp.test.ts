// Servidor MCP: consultas y protocolo completo con un cliente MCP real del SDK (sin red: el
// cliente usa un fetch que llama directamente a `manejar`).
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { describe, expect, it } from "vitest";
import type { Convocatoria, Meta } from "../src/lib/datos";
import { buscar, hoyEnEspana, proximosCierres, resumen, verConvocatoria, type Datos } from "../src/lib/mcp/consultas";
import { manejar } from "../src/lib/mcp/servidor";

const HOY = "2026-12-20";
const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };

function conv(extra: Partial<Convocatoria>): Convocatoria {
  return {
    referencia: "BOE-A-2026-1", titulo: "ADMINISTRATIVO/A", organismo: "Ayuntamiento de Sevilla",
    ambito: "LOCAL", comunidad: "ANDALUCÍA", provincia: "SEVILLA", grupo_codigo: "C1", grupo_origen: "anuncio",
    grupo: "C1", cuerpo: null, seleccion: null, via: null, tipo: "CONVOCATORIA", fecha_publicacion: "2026-12-01",
    fecha_disposicion: null, cierre: "2026-12-29", cierre_estimado: true, dias_restantes: 9, estado: "abierto",
    plazas: 3, plazas_libres: null, plazas_internas: null, plazas_discapacidad: null,
    plazas_detalle: { convocadas: 3 }, fuente: "BOE", descripcion: "Resolución del Ayuntamiento de Sevilla",
    titulacion: null, requisitos: null, observaciones: null, nivel_titulacion: null, unidad: null,
    boe_id: "BOE-A-2026-1", diario: "BOE", plazos: [{ inicio: "2026-12-02", fin: "2026-12-29", estimado: true, mas_informacion: null }],
    disposiciones: [], enlaces: { pdf: "https://www.boe.es/x.pdf", info: "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1", pruebas: null, web: null },
    ...extra,
  } as Convocatoria;
}

const meta = {
  schema_version: 1, indice_actualizado: "2026-12-20T07:30:00+0100", estados_a_fecha: HOY,
  seleccion: { solo_vigentes: true, incluye_bolsas: false, requisitos: true, fuentes: ["BOE"] },
  totales: { convocatorias: 4, por_fuente: { BOE: 4 }, por_estado: {} }, fuente_pag: {}, cobertura_boe: null,
  festivos_nacionales: [], publicadas_por_semana: [], aviso: "",
  atribucion: [{ nombre: "Boletín Oficial del Estado (BOE)", titular: "AEBOE", cita: "Basado en datos de la Agencia Estatal Boletín Oficial del Estado", url: "https://www.boe.es", condiciones: "https://www.boe.es/informacion/aviso_legal/index.php" }],
} as unknown as Meta;

const datos: Datos = {
  meta,
  convocatorias: [
    conv({}),
    conv({ referencia: "BOE-A-2026-2", titulo: "Policía Local", organismo: "Ayuntamiento de Madrid", comunidad: "MADRID, COMUNIDAD DE", provincia: "MADRID", grupo_codigo: "C1", plazas: 40, cierre: "2026-12-22", fecha_publicacion: "2026-12-15" }),
    conv({ referencia: "BOE-A-2026-3", titulo: "Cuerpos de la AGE", organismo: "Ministerio", ambito: "NACIONAL", comunidad: null, provincia: null, grupo_codigo: null, grupos: ["C2", "C1", "A2"], plazas: 14373, cierre: "2027-01-10" }),
    conv({ referencia: "BOE-A-2026-4", titulo: "Ya cerrada", cierre: "2026-12-10", estado: "cerrado" }),
  ],
};

describe("consultas", () => {
  it("busca por texto sin tildes ni mayúsculas, por lugar y por grupo", () => {
    expect(buscar(datos, { texto: "policia" }, ctx).convocatorias.map((c) => c.referencia)).toEqual(["BOE-A-2026-2"]);
    expect(buscar(datos, { lugar: "andalucia" }, ctx).total).toBe(1);
    expect(buscar(datos, { lugar: "Comunidad de Madrid" }, ctx).total).toBe(1);
    // Una convocatoria de varios grupos aparece al filtrar por cualquiera de ellos.
    expect(buscar(datos, { grupo: "A2" }, ctx).convocatorias.map((c) => c.referencia)).toEqual(["BOE-A-2026-3"]);
    expect(buscar(datos, { administracion: "estatal" }, ctx).total).toBe(1);
  });

  it("no devuelve cerradas, ordena por cierre y respeta el límite", () => {
    const r = buscar(datos, {}, ctx);
    expect(r.total).toBe(3);
    expect(r.convocatorias.map((c) => c.plazo?.cierre)).toEqual(["2026-12-22", "2026-12-29", "2027-01-10"]);
    expect(buscar(datos, { orden: "plazas", limite: 1 }, ctx).convocatorias[0].plazas).toBe(14373);
    expect(buscar(datos, { limite: 500 }, ctx).devueltas).toBe(3);
  });

  it("las fechas estimadas llevan un día de margen y enlaces absolutos", () => {
    const c = buscar(datos, { texto: "administrativo" }, ctx).convocatorias[0];
    expect(c.plazo).toMatchObject({ cierre: "2026-12-29", estimado: true, presentar_antes_de: "2026-12-28", dias_restantes: 9 });
    expect(c.url_ficha).toBe("https://ejemplo.test/convocatoria/BOE-A-2026-1/");
    expect(c.titulo).toBe("Administrativo/a");
  });

  it("ver, próximos cierres y resumen", () => {
    expect(verConvocatoria(datos, "boe-a-2026-1", ctx)?.referencia).toBe("BOE-A-2026-1");
    expect(verConvocatoria(datos, "BOE-A-9999-9", ctx)).toBeNull();
    const pc = proximosCierres(datos, { dias: 10 }, ctx);
    expect(pc.hasta).toBe("2026-12-29");
    expect(pc.por_dia.map((d) => d.fecha)).toEqual(["2026-12-22", "2026-12-29"]);
    const r = resumen(datos, "administracion", ctx);
    expect(r.abiertas).toBe(3);
    expect(r.filas.find((f) => f.nombre === "Administración del Estado")?.plazas).toBe(14373);
    expect(r.fuente.cita).toBe("Basado en datos de la Agencia Estatal Boletín Oficial del Estado");
  });

  it("hoy en España", () => {
    expect(hoyEnEspana(new Date("2026-12-31T23:30:00Z"))).toBe("2027-01-01");
  });
});

describe("protocolo MCP", () => {
  const conectar = async () => {
    const fetchLocal = (input: string | URL | Request, init?: RequestInit) => manejar(new Request(input, init), datos);
    const cliente = new Client({ name: "test", version: "1.0.0" });
    await cliente.connect(new StreamableHTTPClientTransport(new URL("https://ejemplo.test/mcp"), { fetch: fetchLocal as typeof fetch }));
    return cliente;
  };

  it("se presenta, anuncia instrucciones y 4 herramientas de solo lectura", async () => {
    const cliente = await conectar();
    expect(cliente.getServerVersion()?.name).toBe("oposiciones-abiertas");
    expect(cliente.getInstructions()).toContain("Boletín Oficial del Estado");
    const { tools } = await cliente.listTools();
    expect(tools.map((t) => t.name).sort()).toEqual(["buscar_convocatorias", "proximos_cierres", "resumen_convocatorias", "ver_convocatoria"]);
    for (const t of tools) expect(t.annotations?.readOnlyHint).toBe(true);
    await cliente.close();
  });

  it("ejecuta herramientas y devuelve texto y datos estructurados con la cita del BOE", async () => {
    const cliente = await conectar();
    const r = await cliente.callTool({ name: "buscar_convocatorias", arguments: { lugar: "Sevilla" } });
    const estructura = r.structuredContent as { total: number; fuente: { cita: string } };
    expect(estructura.total).toBe(1);
    expect(estructura.fuente.cita).toContain("Agencia Estatal Boletín Oficial del Estado");
    expect(JSON.parse((r.content as { text: string }[])[0].text).total).toBe(1);
    await cliente.close();
  });

  it("valida los parámetros y avisa de referencias inexistentes", async () => {
    const cliente = await conectar();
    const malo = await cliente.callTool({ name: "buscar_convocatorias", arguments: { grupo: "Z9" } });
    expect(malo.isError).toBe(true);
    const nada = await cliente.callTool({ name: "ver_convocatoria", arguments: { referencia: "BOE-A-9999-9" } });
    expect(nada.isError).toBe(true);
    expect((nada.content as { text: string }[])[0].text).toContain("buscar_convocatorias");
    await cliente.close();
  });

  it("responde a CORS y rechaza métodos no válidos sin romperse", async () => {
    const pre = await manejar(new Request("https://ejemplo.test/mcp", { method: "OPTIONS" }), datos);
    expect(pre.status).toBe(204);
    expect(pre.headers.get("access-control-allow-origin")).toBe("*");
    const get = await manejar(new Request("https://ejemplo.test/mcp", { method: "GET", headers: { accept: "text/event-stream" } }), datos);
    expect(get.status).toBeGreaterThanOrEqual(400);
    expect(get.headers.get("access-control-allow-origin")).toBe("*");
  });
});
