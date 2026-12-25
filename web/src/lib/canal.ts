// Dirección pública del canal de Telegram: variable TELEGRAM_ENLACE del repositorio, solo al construir. Mientras esté
// vacía no se enseña nada en ninguna página. Son enlaces normales: sin scripts ni píxeles de Telegram.

/** La dirección si es la de un canal; si no, vacía: una errata no puede publicar un enlace roto ni parar la web. */
export function enlaceCanal(valor: string | undefined): string {
  const enlace = (valor ?? "").trim();
  if (/^https:\/\/t\.me\/(?:[a-z]\w{3,31}|\+[\w-]{10,40})\/?$/i.test(enlace)) return enlace;
  if (enlace) console.warn("TELEGRAM_ENLACE no es la dirección de un canal (https://t.me/…): no se enseña");
  return "";
}

export const CANAL = enlaceCanal(process.env.TELEGRAM_ENLACE);
