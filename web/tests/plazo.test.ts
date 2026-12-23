import { describe, expect, it } from "vitest";
import { plazoDe, vistaPlazo } from "../src/lib/plazo";
import type { Convocatoria } from "../src/lib/datos";

const c = {
  estado: "abierto", cierre: "2026-12-24", cierre_estimado: true,
  plazos: [{ inicio: "2026-11-26", fin: "2026-12-24", estimado: true, mas_informacion: null }],
} as unknown as Convocatoria;
const centro = (hoy: string) => vistaPlazo(plazoDe(c), hoy).barra?.centro;

describe("contador de días del plazo", () => {
  it("cuentan el día en que abre y el día en que cierra", () => {
    expect(centro("2026-11-26")).toBe("Primer día");
    expect(centro("2026-11-27")).toBe("Día 2 de 29");
    expect(centro("2026-12-23")).toBe("Día 28 de 29");
    expect(centro("2026-12-24")).toBe("Día 29 de 29");
  });
});
