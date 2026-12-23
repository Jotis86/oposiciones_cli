// Convocatorias y metadatos de prueba compartidos por los tests de la web.
import type { Convocatoria, Meta } from "../src/lib/datos";
import estudios from "./estudios.json";
import lugares from "./lugares.json";

export const HOY = "2026-12-20";

export function conv(extra: Partial<Convocatoria>): Convocatoria {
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

export const meta = {
  schema_version: 1, indice_actualizado: "2026-12-20T07:30:00+0100", estados_a_fecha: HOY,
  seleccion: { solo_vigentes: true, incluye_bolsas: false, requisitos: true, fuentes: ["BOE"] },
  totales: { convocatorias: 4, por_fuente: { BOE: 4 }, por_estado: {} }, fuente_pag: {}, cobertura_boe: null,
  lugares, estudios, festivos_nacionales: [], publicadas_por_semana: [], aviso: "",
  atribucion: [{ nombre: "Boletín Oficial del Estado (BOE)", titular: "AEBOE", cita: "Basado en datos de la Agencia Estatal Boletín Oficial del Estado", url: "https://www.boe.es", condiciones: "https://www.boe.es/informacion/aviso_legal/index.php" }],
} as unknown as Meta;
