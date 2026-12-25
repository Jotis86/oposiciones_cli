// Freno de las descargas a los diarios, con el reloj simulado.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LimiteSuperado, limitador } from "../src/lib/mcp/limite";

const tarda = (ms: number) => () => new Promise<number>((r) => setTimeout(() => r(ms), ms));

describe("limitador", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("no pasa del máximo a la vez y atiende a los demás por orden", async () => {
    const turno = limitador({ aLaVez: 2, porMinuto: 100, esperaMs: 10_000 });
    let ahora = 0;
    let maximo = 0;
    const orden: number[] = [];
    const todas = Array.from({ length: 6 }, (_, i) =>
      turno(async () => {
        orden.push(i);
        maximo = Math.max(maximo, ++ahora);
        await tarda(100)();
        ahora--;
      }));
    await vi.advanceTimersByTimeAsync(1000);
    await Promise.all(todas);
    expect(maximo).toBe(2);
    expect(orden).toEqual([0, 1, 2, 3, 4, 5]);
  });

  it("agotado el minuto, rechaza al momento y vuelve a dejar pasar después", async () => {
    const turno = limitador({ aLaVez: 10, porMinuto: 3, esperaMs: 10_000 });
    await Promise.all([1, 2, 3].map(() => turno(async () => 1)));
    const pedir = vi.fn(async () => 1);
    await expect(turno(pedir)).rejects.toBeInstanceOf(LimiteSuperado);
    expect(pedir).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(60_001);
    await expect(turno(pedir)).resolves.toBe(1);
  });

  it("si falta poco para el minuto siguiente, espera y pasa aunque no haya nada en marcha", async () => {
    const turno = limitador({ aLaVez: 10, porMinuto: 1, esperaMs: 10_000 });
    await turno(async () => 1);
    await vi.advanceTimersByTimeAsync(55_000);
    const segunda = turno(async () => 2);
    await vi.advanceTimersByTimeAsync(5_100);
    await expect(segunda).resolves.toBe(2);
  });

  it("quien espera demasiado se va, y un fallo libera su sitio", async () => {
    const turno = limitador({ aLaVez: 1, porMinuto: 100, esperaMs: 1000 });
    const lenta = turno(tarda(5000));
    const espera = expect(turno(async () => 1)).rejects.toBeInstanceOf(LimiteSuperado);
    await vi.advanceTimersByTimeAsync(5000);
    await espera;
    await lenta;
    await expect(turno(async () => { throw new Error("fallo"); })).rejects.toThrow("fallo");
    await expect(turno(async () => 2)).resolves.toBe(2);
  });
});
