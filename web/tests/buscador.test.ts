// Buscador de la web: entiende puesto y lugar en una sola caja, da lo mismo que el MCP y no
// esconde lo que el anuncio no aclara.
import { describe, expect, it } from "vitest";
import { VACIO, buscarEnWeb, ligera, opcionesLugar, otrosNombres, salidas, separarGrupo, separarLugar } from "../src/lib/buscador";
import type { Convocatoria } from "../src/lib/datos";
import { puesto, reabierta, sinNumeral } from "../src/lib/formato";
import { buscar, vigentes, type Datos } from "../src/lib/mcp/consultas";
import { HOY, conv, meta } from "./datos-prueba";

const convocatorias = [
  conv({ referencia: "SE1" }),
  conv({ referencia: "LU1", titulo: "Auxiliar administrativo", organismo: "Ayuntamiento de Lugo", comunidad: "GALICIA", provincia: "LUGO", grupo_codigo: "C2", cierre: "2026-12-22" }),
  conv({ referencia: "PO1", titulo: "Policía Local", organismo: "Ayuntamiento de Vigo", comunidad: "GALICIA", provincia: "PONTEVEDRA", plazas_detalle: { libres: 0, internas: 2 } }),
  conv({ referencia: "PO2", titulo: "Administrativo", organismo: "Ayuntamiento de Vigo", comunidad: "GALICIA", provincia: "PONTEVEDRA", grupo_codigo: null, plazas_detalle: { libres: 1 } }),
  conv({ referencia: "ES1", titulo: "Cuerpo General Administrativo", organismo: "Ministerio", ambito: "NACIONAL", comunidad: null, provincia: null }),
  conv({ referencia: "UN1", titulo: "Escala de Gestión", organismo: "Universidad de Lugo", ambito: "AUTONÓMICO", comunidad: null, provincia: null, descripcion: null }),
  conv({ referencia: "SF1", titulo: "Administrativo", comunidad: "GALICIA", provincia: "LUGO", cierre: null, estado: "desconocido" }),
  conv({ referencia: "CE1", titulo: "Administrativo", comunidad: "GALICIA", provincia: "LUGO", cierre: "2026-12-10", estado: "cerrado" }),
];
const datos: Datos = { meta, convocatorias };
// Lo que de verdad recibe el navegador.
const web: Datos = { meta: { lugares: meta.lugares } as never, convocatorias: convocatorias.filter((c) => c.estado !== "cerrado").map(ligera) as Convocatoria[] };
const ctx = { hoy: HOY, origen: "https://x.es", base: "/" };
const busca = (f: Partial<typeof VACIO>) => buscarEnWeb(web, { ...VACIO, ...f }, ctx);

describe("buscador de la web", () => {
  it("separa el lugar del puesto", () => {
    expect(separarLugar("Administrativo en Galicia", meta.lugares)).toEqual({ texto: "administrativo en", lugar: "galicia" });
    expect(separarLugar("bombero en la provincia de Madrid", meta.lugares)).toEqual({ texto: "bombero", lugar: "madrid" });
    expect(separarLugar("A Coruña enfermera", meta.lugares)).toEqual({ texto: "enfermera", lugar: "a coruna" });
    expect(separarLugar("policía local Vigo", meta.lugares).lugar).toBeNull();
  });

  it("busca puesto y lugar en la misma caja, también municipios", () => {
    expect(busca({ q: "administrativo en Galicia" }).referencias).toEqual(["LU1", "PO2"]);
    expect(busca({ q: "administrativo en Vigo" }).referencias).toEqual(["PO2"]);
    expect(busca({ q: "administrativo", lugar: "p:LUGO" }).referencias).toEqual(["LU1"]);
    expect(busca({ q: "universidad de Lugo" }).referencias).toEqual(["UN1"]);
  });

  it("las que abren hoy: la IA las da por abiertas y el buscador las encuentra", () => {
    const c = conv({ referencia: "PX1", titulo: "Jardinero", estado: "proximo", cierre: "2027-01-20", plazos: [{ inicio: HOY, fin: "2027-01-20", estimado: true, mas_informacion: null }] as never });
    expect(vigentes({ meta, convocatorias: [c] }, ctx)[0]!.estado).toBe("abierto");
    expect(vigentes({ meta, convocatorias: [c] }, { ...ctx, hoy: "2026-12-19" })[0]!.estado).toBe("proximo");
    expect(buscarEnWeb({ ...web, convocatorias: [ligera(c) as Convocatoria] }, { ...VACIO, q: "jardinero" }, ctx).referencias).toEqual(["PX1"]);
  });

  it("encuentra lo mismo que el MCP", () => {
    for (const [texto, lugar] of [["administrativo", "Galicia"], ["policía", "Pontevedra"], ["administrativo", undefined], [undefined, "Andalucía"]] as const)
      for (const grupo of [undefined, "C1", "C2"] as const) {
        const mcp = buscar(datos, { texto, lugar, grupo, limite: 50 }, ctx);
        const r = busca({ q: [texto, lugar].filter(Boolean).join(" en "), grupo: grupo ?? "" });
        expect(r.referencias).toEqual(mcp.convocatorias.map((c) => c.referencia));
        expect(r.sinGrupo).toBe(mcp.sin_grupo?.total ?? 0);
        expect(r.estatales).toBe(mcp.estatales?.total ?? 0);
        expect(r.sinFecha).toBe(mcp.sin_fecha_de_cierre?.total ?? 0);
      }
  });

  it("avisa de lo que no se sabe y lo añade si se pide", () => {
    const r = busca({ q: "administrativo en Galicia", grupo: "C1" });
    expect(r).toMatchObject({ referencias: [], sinGrupo: 1, estatales: 1, sinFecha: 1 });
    expect(busca({ q: "administrativo en Galicia", grupo: "C1", conSinGrupo: true, conEstatales: true, conSinFecha: true }).referencias).toEqual(["ES1", "PO2", "SF1"]);
  });

  it("turno libre: quita las que no tienen y cuenta las que no lo dicen", () => {
    const r = busca({ q: "Galicia", libre: true });
    expect(r.referencias).toEqual(["LU1", "PO2"]);
    expect(r.turnoSinDato).toBe(1);
  });

  it("no enseña nada cerrado y filtra por semana", () => {
    expect(busca({}).referencias).not.toContain("CE1");
    expect(busca({ semana: true }).referencias).toEqual(["LU1"]);
    expect(buscarEnWeb(web, VACIO, { ...ctx, hoy: "2026-12-23" }).referencias).not.toContain("LU1");
  });

  it("el desplegable agrupa las provincias en su comunidad", () => {
    expect(opcionesLugar(convocatorias).map((c) => [c.nombre, c.provincias.map((p) => p.nombre)])).toEqual([["Andalucía", ["Sevilla"]], ["Galicia", ["Lugo", "Pontevedra"]]]);
  });

  it("entiende el grupo escrito y no confunde una letra suelta", () => {
    expect(separarGrupo("administrativo C1")).toEqual({ texto: "administrativo", grupo: "C1" });
    expect(separarGrupo("grupo B")).toEqual({ texto: "", grupo: "B" });
    expect(separarGrupo("personal b").grupo).toBe("");
    expect(busca({ q: "C2" }).referencias).toEqual(busca({ grupo: "C2" }).referencias);
  });

  it("sin resultados, ofrece por dónde seguir y solo lo que da algo", () => {
    const sin = (f: Partial<typeof VACIO>) => salidas(web, { ...VACIO, ...f }, ctx);
    expect(sin({ q: "polisia" }).opciones[0]!.texto).toBe("¿Querías decir «policía»?");
    expect(sin({ q: "administrativo galisia" }).opciones[0]!.filtros.q).toBe("administrativo Galicia");
    const cuenca = sin({ q: "policía cuenca" });
    expect(cuenca.opciones.map((o) => o.filtros.q)).not.toContain("policía cuenca");
    expect(sin({ q: "policía xxxxx" })).toMatchObject({ sobra: ["xxxxx"], opciones: [{ filtros: { q: "policía" } }] });
    expect(sin({ q: "bachillerato" }).opciones[0]!.filtros).toMatchObject({ q: "", grupo: "C1" });
    for (const f of [{ q: "polisia" }, { q: "policía", grupo: "C2" as const }, { lugar: "p:LUGO", grupo: "A1" as const }])
      for (const o of sin(f).opciones) expect(buscarEnWeb(web, o.filtros, ctx).referencias.length).toBeGreaterThan(0);
  });

  it("el menú de lugar entiende los otros nombres", () => {
    expect(otrosNombres("c:PAÍS VASCO", meta.lugares)).toContain("euskadi");
    expect(otrosNombres("p:BIZKAIA", meta.lugares)).toContain("vizcaya");
    expect(otrosNombres("c:BALEARS, ILLES", meta.lugares)).toEqual(expect.arrayContaining(["baleares", "mallorca"]));
  });
});

describe("textos del anuncio", () => {
  it("quita la numeración y nada más", () => {
    expect(sinNumeral("Titulación 3.7 Las personas aspirantes")).toBe("Las personas aspirantes");
    expect(sinNumeral("Titulación y otros requisitos 3.10 Las personas")).toBe("Las personas");
    expect(sinNumeral("c) Estar en posesión")).toBe("Estar en posesión");
    expect(sinNumeral("3.5 euros por solicitud")).toBe("3.5 euros por solicitud");
    expect(sinNumeral("Titulación universitaria")).toBe("Titulación universitaria");
  });
  it("la reapertura no tapa el puesto", () => {
    const c = conv({ titulo: "Reapertura para algunas de estas plazas: Conserje" });
    expect([puesto(c), reabierta(c)]).toEqual(["Conserje", true]);
  });
});
