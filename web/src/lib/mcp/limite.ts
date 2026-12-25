// Freno de las descargas a los diarios oficiales: cuántas a la vez y cuántas por minuto. Vale para cada copia
// de la función que tenga en marcha Vercel, no para todas juntas: el límite por IP está en su cortafuegos.

/** Hay demasiadas consultas: no se ha llegado a pedir nada al diario. */
export class LimiteSuperado extends Error {}

export interface Limites {
  aLaVez: number;
  porMinuto: number;
  /** Lo que se espera turno, como mucho, antes de rechazar. */
  esperaMs: number;
}

const MINUTO = 60_000;

export function limitador({ aLaVez, porMinuto, esperaMs }: Limites) {
  let enMarcha = 0;
  let inicios: number[] = [];
  const cola: { entrar: () => void; salir: ReturnType<typeof setTimeout> }[] = [];

  const cabe = () => {
    const desde = Date.now() - MINUTO;
    inicios = inicios.filter((t) => t > desde);
    return enMarcha < aLaVez && inicios.length < porMinuto;
  };
  const ocupar = () => {
    enMarcha++;
    inicios.push(Date.now());
  };
  const avanzar = () => {
    while (cola.length && cabe()) {
      const siguiente = cola.shift()!;
      clearTimeout(siguiente.salir);
      ocupar();
      siguiente.entrar();
    }
  };
  const turno = () =>
    new Promise<void>((entrar, rechazar) => {
      if (!cola.length && cabe()) {
        ocupar();
        return entrar();
      }
      // Con el minuto agotado, esperar unos segundos no arregla nada.
      const hueco = inicios.length >= porMinuto ? inicios[0] + MINUTO - Date.now() : 0;
      if (hueco > esperaMs) return rechazar(new LimiteSuperado("demasiadas consultas"));
      if (hueco) setTimeout(avanzar, hueco + 1);
      const puesto = {
        entrar,
        salir: setTimeout(() => {
          cola.splice(cola.indexOf(puesto), 1);
          rechazar(new LimiteSuperado("demasiadas consultas"));
        }, esperaMs),
      };
      cola.push(puesto);
    });

  return async <T>(pedir: () => Promise<T>): Promise<T> => {
    await turno();
    try {
      return await pedir();
    } finally {
      enMarcha--;
      avanzar();
    }
  };
}
