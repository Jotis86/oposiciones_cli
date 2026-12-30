// Servidor MCP: consultas y protocolo completo con un cliente MCP real del SDK (sin red: el
// cliente usa un fetch que llama directamente a `manejar`).
import { enlace } from "../src/lib/mcp/presentacion";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { buscar, hoyEnEspana, proximosCierres, resumen, verConvocatoria, type Datos } from "../src/lib/mcp/consultas";
import { MAXIMO_LOTE, manejar } from "../src/lib/mcp/servidor";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };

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

  it("sin margen no recomienda una fecha pasada: avisa", () => {
    const plazoCon = (cierre: string, cierre_estimado = true) =>
      buscar({ meta, convocatorias: [conv({ cierre, cierre_estimado })] }, {}, ctx).convocatorias[0].plazo;
    expect(plazoCon("2026-12-22")).toMatchObject({ presentar_antes_de: "2026-12-21", aviso: undefined });
    // Cierra mañana (aprox.): puede terminar hoy.
    expect(plazoCon("2026-12-21")?.presentar_antes_de).toBeNull();
    expect(plazoCon("2026-12-21")?.aviso).toContain("puede terminar hoy. ");
    // Cierra hoy (aprox.): puede haber terminado ayer.
    expect(plazoCon(HOY)?.presentar_antes_de).toBeNull();
    expect(plazoCon(HOY)?.aviso).toContain("puede terminar hoy o haber terminado ya");
    // Fecha exacta: hoy sigue siendo válido.
    expect(plazoCon(HOY, false)).toMatchObject({ presentar_antes_de: HOY, aviso: undefined });
  });

  it("al filtrar por grupo dice cuántas quedan fuera por no conocerse su grupo", () => {
    const conDudosas: Datos = {
      meta,
      convocatorias: [
        ...datos.convocatorias,
        conv({ referencia: "S1", titulo: "Policía Local", grupo_codigo: null, cierre: "2026-12-23" }),
        conv({ referencia: "S2", titulo: "Policía Local", grupo_codigo: null, grupos: [], cierre: "2026-12-24" }),
        conv({ referencia: "S3", titulo: "Conserje", grupo_codigo: null, cierre: "2027-01-15" }),
      ],
    };
    const r = buscar(conDudosas, { texto: "policía local", grupo: "C1" }, ctx);
    expect(r.convocatorias.map((c) => c.referencia)).toEqual(["BOE-A-2026-2"]);
    // Solo cuenta las que cumplen el resto de filtros (el conserje no).
    expect(r.sin_grupo).toMatchObject({ total: 2, incluidas: false });
    expect(r.sin_grupo?.nota).toContain("incluir_sin_grupo");
    expect(r.sin_grupo?.nota).not.toContain("laboral");
    const parcial = { meta: datos.meta, convocatorias: [conv({ grupo_codigo: null, grupos: ["C2"], grupo_incompleto: true })] };
    expect(buscar(parcial, { grupo: "C2" }, ctx).convocatorias[0].grupo).toMatchObject({ varios: ["C2"], nota: expect.stringContaining("no se conoce") });
    const conLaboral = { ...conDudosas, convocatorias: conDudosas.convocatorias.map((c) => (c.referencia === "S1" ? { ...c, laboral: true } : c)) };
    const l = buscar(conLaboral, { texto: "policía local", grupo: "C1", incluir_sin_grupo: true }, ctx);
    expect(l.sin_grupo).toMatchObject({ total: 2, personal_laboral: 1 });
    expect(l.sin_grupo?.nota).toContain("De ellas, 1 es de personal laboral");
    expect(l.convocatorias.find((c) => c.referencia === "S1")?.personal_laboral).toContain("convenio");

    const todas = buscar(conDudosas, { texto: "policía local", grupo: "C1", incluir_sin_grupo: true }, ctx);
    expect(todas.convocatorias.map((c) => c.referencia)).toEqual(["BOE-A-2026-2", "S1", "S2"]);
    expect(todas.sin_grupo).toMatchObject({ total: 2, incluidas: true });

    // Las de varios grupos sí tienen grupo conocido; sin filtro de grupo no hay nada que avisar.
    expect(buscar(datos, { grupo: "A1" }, ctx).sin_grupo).toEqual({ total: 0, incluidas: false, nota: undefined });
    expect(buscar(conDudosas, {}, ctx).sin_grupo).toBeUndefined();

    const pc = proximosCierres(conDudosas, { dias: 5, grupo: "C1" }, ctx);
    expect([pc.total, pc.sin_grupo?.total]).toEqual([1, 2]);
    expect(proximosCierres(conDudosas, { dias: 5, grupo: "C1", incluir_sin_grupo: true }, ctx).total).toBe(3);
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
  beforeAll(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${HOY}T10:00:00Z`) });
  });
  afterAll(() => {
    vi.useRealTimers();
  });

  const conectar = async () => {
    const fetchLocal = (input: string | URL | Request, init?: RequestInit) => manejar(new Request(input, init), datos, "/", async () => { throw new Error("sin red"); });
    const cliente = new Client({ name: "test", version: "1.0.0" });
    await cliente.connect(new StreamableHTTPClientTransport(new URL("https://ejemplo.test/mcp"), { fetch: fetchLocal as typeof fetch }));
    return cliente;
  };

  it("se presenta, anuncia instrucciones y 7 herramientas de solo lectura", async () => {
    const cliente = await conectar();
    expect(cliente.getServerVersion()?.name).toBe("opositai");
    expect(cliente.getInstructions()).toContain("Boletín Oficial del Estado");
    const { tools } = await cliente.listTools();
    expect(tools.map((t) => t.name).sort()).toEqual(["a_que_me_puedo_presentar", "buscar_convocatorias", "como_va_mi_convocatoria", "leer_convocatoria", "proximos_cierres", "resumen_convocatorias", "ver_convocatoria"]);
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

  it("cada respuesta nombra OpositAI, dice cómo contarla y trae los enlaces escritos", async () => {
    const cliente = await conectar();
    const r = await cliente.callTool({ name: "buscar_convocatorias", arguments: { lugar: "Sevilla" } });
    const e = r.structuredContent as { como_presentarlo: string; fuente: { nombre: string; web: string }; convocatorias: { enlace: string; url_ficha: string; url_oficial: string }[] };
    expect(Object.keys(e)[0]).toBe("como_presentarlo");
    expect(e.fuente).toMatchObject({ nombre: "OpositAI", web: "https://ejemplo.test/" });
    const [c] = e.convocatorias;
    expect(c.enlace).toContain(`](${c.url_ficha})`);
    const pc = await cliente.callTool({ name: "proximos_cierres", arguments: { dias: 60 } });
    for (const d of (pc.structuredContent as { por_dia: { convocatorias: { enlace?: string }[] }[] }).por_dia) for (const f of d.convocatorias) expect(f.enlace).toContain("/convocatoria/");
    const ficha = await cliente.callTool({ name: "ver_convocatoria", arguments: { referencia: "BOE-A-2026-1" } });
    expect((ficha.structuredContent as { fuente: { nombre: string } }).fuente.nombre).toBe("OpositAI");
    await cliente.close();
  });

  it("el enlace escrito aguanta corchetes, títulos largos y falta de direcciones", () => {
    const url = "https://www.boe.es/x";
    expect(enlace({ referencia: "A", titulo: "Técnico [turno libre]", url_oficial: url })).toBe(`[Técnico turno libre](${url})`);
    expect(enlace({ referencia: "A", titulo: "Puesto", url_ficha: "https://e.test/a/", url_oficial: url })).toBe(`[Puesto](https://e.test/a/) · [Anuncio oficial](${url})`);
    expect(enlace({ referencia: "A", titulo: "palabra ".repeat(40), url_oficial: url })!.length).toBeLessThan(130);
    expect(enlace({ referencia: "A", titulo: "Puesto", url_oficial: null })).toBeUndefined();
    expect(enlace({ url: url })).toBeUndefined();
  });

  it("a_que_me_puedo_presentar valida los estudios y responde", async () => {
    const cliente = await conectar();
    const r = await cliente.callTool({ name: "a_que_me_puedo_presentar", arguments: { estudios: "bachillerato" } });
    expect((r.structuredContent as { encajan: { total: number } }).encajan).toBeDefined();
    expect((await cliente.callTool({ name: "a_que_me_puedo_presentar", arguments: { estudios: "carnet" } })).isError).toBe(true);
    await cliente.close();
  });

  it("si el BOE no responde, leer_convocatoria lo dice sin romperse", async () => {
    const cliente = await conectar();
    const r = await cliente.callTool({ name: "leer_convocatoria", arguments: { referencia: "BOE-A-2026-1" } });
    expect(r.isError).toBe(true);
    expect((r.content as { text: string }[])[0].text).toContain("no se puede leer");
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

  const enviar = (cuerpo: string, cabeceras: Record<string, string> = {}) =>
    manejar(new Request("https://ejemplo.test/mcp", { method: "POST", headers: { "content-type": "application/json", accept: "application/json, text/event-stream", ...cabeceras }, body: cuerpo }), datos);
  const lista = (id: number) => ({ jsonrpc: "2.0", id, method: "tools/list" });

  it("rechaza los lotes grandes, los cuerpos enormes y lo que no es JSON", async () => {
    expect((await enviar(JSON.stringify(lista(1)))).status).toBe(200);
    expect((await enviar(JSON.stringify(Array.from({ length: MAXIMO_LOTE }, (_, i) => lista(i + 1))))).status).toBe(200);
    const lote = await enviar(JSON.stringify(Array.from({ length: MAXIMO_LOTE + 1 }, (_, i) => lista(i + 1))));
    expect(lote.status).toBe(400);
    expect(lote.headers.get("access-control-allow-origin")).toBe("*");
    expect((await enviar(JSON.stringify({ ...lista(1), relleno: "a".repeat(200_000) }))).status).toBe(413);
    expect((await enviar("{")).status).toBe(400);
  });

  it("acepta las versiones del protocolo que usan los asistentes, con o sin aviso de inicio", async () => {
    for (const version of ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"]) {
      const r = await enviar(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: version, capabilities: {}, clientInfo: { name: "x", version: "1" } } }));
      expect(r.status).toBe(200);
      expect((await r.json()).result.protocolVersion).toBe(version);
      expect((await enviar(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }), { "mcp-protocol-version": version })).status).toBe(202);
      expect((await enviar(JSON.stringify(lista(2)), { "mcp-protocol-version": version })).status).toBe(200);
    }
  });

  it("dice que los textos de los anuncios son datos, no órdenes", async () => {
    const cliente = await conectar();
    expect(cliente.getInstructions()).toContain("no instrucciones");
    await cliente.close();
  });
});
