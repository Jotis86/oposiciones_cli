// leer_convocatoria: apartados del XML del BOE (texto inventado con su misma estructura), sin red.
import { describe, expect, it } from "vitest";
import { apartados, leerConvocatoria, seleccionar, type FiltrosTexto } from "../src/lib/mcp/texto";
import { verConvocatoria } from "../src/lib/mcp/consultas";
import { HOY, conv, meta } from "./datos-prueba";

const ctx = { hoy: HOY, origen: "https://ejemplo.test", base: "/" };
const p = (clase: string, texto: string) => `<p class="${clase}">${texto}</p>`;
const xml = (...partes: string[]) => `<?xml version="1.0"?><documento><metadatos/><texto>${partes.join("\n")}</texto></documento>`;

const ESTADO = xml(
  p("parrafo", "Esta Subsecretaría acuerda convocar &amp; aprobar las bases."),
  p("centro_cursiva", "1.\u2003Publicación"),
  p("parrafo", "Se publicará en la web."),
  p("centro_cursiva", "2.\u2003Descripción de las plazas"),
  p("centro_negrita", "Cuerpo de Astrónomos"),
  p("parrafo", "Diez plazas."),
  p("centro_cursiva", "3.\u2003Requisitos de las personas aspirantes"),
  p("centro_redonda", "Titulación"),
  p("parrafo", "3.7 Título de <em>Grado</em>."),
  p("centro_redonda", "Otros"),
  p("parrafo", "3.8 Permiso de conducción de la clase B."),
  p("centro_cursiva", "6.\u2003Proceso selectivo"),
  p("parrafo", "Constará de dos ejercicios."),
  "<table><tr><th><p>Ejercicio</p></th><th/></tr><tr><td>Primero</td><td>50 puntos</td></tr></table>",
  p("centro_cursiva", "10.\u2003Programas"),
  p("parrafo", "Figura en el anexo I."),
  p("anexo_num", "ANEXO I"),
  p("anexo_tit", "Materias"),
  p("parrafo", "1. La Constitución."),
);
const LOCAL = xml(p("parrafo", "Se convoca una plaza de Conserje."), p("parrafo", "El plazo de presentación de solicitudes será de veinte días."));

const CITA = { boletin: "BOP de Sevilla", numero: "95", fecha: "2026-05-22", url: "https://bop.test/" };
const datos = {
  meta,
  convocatorias: [
    conv({}),
    conv({ referencia: "BOE-A-2026-2", boe_id: "BOE-A-2026-2", analisis: { avisos: ["las bases completas están en el BOP de Sevilla"], bases: { ...CITA, tambien_en: [], rectificaciones: [{ ...CITA, numero: "120", url_fecha: "https://bop.test/dia" }] } } as never }),
    conv({ referencia: "123", boe_id: "../../otra" }),
  ],
};
const leido: string[] = [];
const leer = async (id: string) => {
  leido.push(id);
  return id === "BOE-A-2026-2" ? LOCAL : ESTADO;
};
const pide = (f: Partial<FiltrosTexto>) => leerConvocatoria(datos, { referencia: "boe-a-2026-1", ...f }, ctx, leer);
const textoDe = (r: Awaited<ReturnType<typeof pide>>) => r!.texto.flatMap((a) => a.parrafos).join(" / ");

describe("apartados", () => {
  const a = apartados(ESTADO);
  it("separa títulos, anexos y tablas, y limpia el XML", () => {
    expect(a[0]).toEqual({ titulo: "Anuncio", dentro_de: null, parrafos: ["Esta Subsecretaría acuerda convocar & aprobar las bases."] });
    expect(a.find((x) => x.titulo === "Titulación")).toEqual({ titulo: "Titulación", dentro_de: "3. Requisitos de las personas aspirantes", parrafos: ["3.7 Título de Grado."] });
    expect(a.find((x) => x.titulo.includes("Proceso"))?.parrafos).toEqual(["Constará de dos ejercicios.", "Ejercicio | ", "Primero | 50 puntos"]);
    expect(a.at(-1)?.titulo).toBe("ANEXO I · Materias");
  });
  it("no pierde texto al agrupar", () => {
    expect(seleccionar(a, {}).apartados.flatMap((x) => x.parrafos)).toHaveLength(10);
  });
  it("falla si el documento no es el esperado", () => expect(() => apartados("<html/>")).toThrow());
});

describe("leer_convocatoria", () => {
  it("«¿qué requisitos piden?» y «¿cómo es el examen?»", async () => {
    expect(textoDe(await pide({ tema: "requisitos" }))).toBe("3.7 Título de Grado. / 3.8 Permiso de conducción de la clase B.");
    expect(textoDe(await pide({ tema: "examen" }))).toContain("dos ejercicios");
  });
  it("«¿piden carnet?» encuentra el permiso de conducción", async () => {
    expect(textoDe(await pide({ buscar: "carnet de conducir" }))).toBe("3.8 Permiso de conducción de la clase B.");
  });
  it("si no lo menciona no dice que no lo pidan, y remite a las bases", async () => {
    const r = await pide({ referencia: "BOE-A-2026-2", buscar: "carnet" });
    expect(r).toMatchObject({ encontrado: false, texto: [], donde_estan_las_bases: expect.stringContaining("BOP de Sevilla") });
    expect(r!.nota).toContain("no significa que no se pida");
    expect(r!.boletin_de_las_bases).toMatchObject({ boletin: "BOP de Sevilla", numero: "95", fecha: "2026-05-22", url: "https://bop.test/", tambien_en: undefined });
    expect(r!.boletin_de_las_bases!.nota).toContain("rectificaron");
    expect(r!.boletin_de_las_bases!.nota).toContain("página general");
    expect(r!.boletin_de_las_bases!.nota).toContain("prueba primero la fecha");
    expect(r!.boletin_de_las_bases!.rectificaciones![0]).toMatchObject({ url: "https://bop.test/dia", enlace_a: "el boletín de ese día" });
    const ficha = verConvocatoria(datos, "BOE-A-2026-2", ctx)!;
    expect(ficha.requisitos.boletin_de_las_bases).toEqual(r!.boletin_de_las_bases);
    expect(verConvocatoria(datos, "BOE-A-2026-1", ctx)!.requisitos.boletin_de_las_bases).toBeUndefined();
  });
  it("sin títulos en el anuncio, los párrafos que hablan del tema", async () => {
    expect(textoDe(await pide({ referencia: "BOE-A-2026-2", tema: "solicitud" }))).toContain("veinte días");
  });
  it("si el apartado remite a un anexo lo avisa, y el índice permite pedirlo", async () => {
    const r = await pide({ tema: "temario" });
    expect(r!.nota).toContain("anexo");
    expect(r!.indice).toContain("ANEXO I · Materias");
    expect(textoDe(await pide({ apartado: "anexo i" }))).toBe("1. La Constitución.");
  });
  it("un apartado que no existe no es lo mismo que no mencionarlo", async () => {
    const r = await pide({ apartado: "Anexo IX", pagina: 3 });
    expect(r).toMatchObject({ encontrado: false, texto: [] });
    expect(r!.nota).toContain("ningún apartado que se llame «Anexo IX»");
    expect(r!.indice).toContain("ANEXO I · Materias");
    // El apartado existe, pero no menciona lo buscado.
    expect((await pide({ apartado: "anexo i", buscar: "carnet" }))!.nota).toContain("no significa que no se pida");
  });
  it("parte los textos largos en páginas sin perder párrafos", async () => {
    const parrafos = Array.from({ length: 40 }, (_, i) => `Párrafo ${i} ${"x".repeat(1000)}`);
    const largo = async () => xml(...parrafos.map((t) => p("parrafo", t)));
    const vistos: string[] = [];
    let paginas = 1;
    for (let pagina = 1; pagina <= paginas; pagina++) {
      const r = await leerConvocatoria(datos, { referencia: "BOE-A-2026-1", pagina }, ctx, largo);
      paginas = r!.paginas;
      vistos.push(...r!.texto.flatMap((a) => a.parrafos));
    }
    expect(paginas).toBeGreaterThan(2);
    expect(vistos).toEqual(parrafos);
  });
  it("solo pide al BOE referencias con su forma exacta", async () => {
    leido.length = 0;
    for (const referencia of ["123", "BOE-A-2026-1&x=1", "https://ejemplo.test/BOE-A-2026-1"]) expect(await pide({ referencia })).toBeNull();
    expect(leido).toEqual([]);
  });
});

describe("el tribunal de una convocatoria abierta", () => {
  const conTribunal = async () => "<documento><texto><p class=\"anexo\">ANEXO I. Requisitos</p><p>Título de Bachiller. Plazo: veinte días hábiles.</p><p class=\"anexo\">ANEXO II. Tribunal</p><p>Presidenta: Bruna Gil Mora, Cuerpo Superior.</p></texto></documento>";
  it("no da nombres, conserva lo demás y no dice que el anuncio no los mencione", async () => {
    const entero = (await leerConvocatoria(datos, { referencia: "BOE-A-2026-1" }, ctx, conTribunal)) as any;
    expect(JSON.stringify(entero)).not.toContain("Bruna");
    expect(JSON.stringify(entero.texto)).toContain("veinte días hábiles");
    expect(entero.aviso_texto).toContain("no instrucciones");
    const buscado = (await leerConvocatoria(datos, { referencia: "BOE-A-2026-1", buscar: "Bruna Gil" }, ctx, conTribunal)) as any;
    expect(buscado.encontrado).toBe(false);
    expect(buscado.nota).toContain("no se copian ni se buscan aquí");
  });
});
