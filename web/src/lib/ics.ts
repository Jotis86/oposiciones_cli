// iCalendar (RFC 5545) de cierres de plazo, con el mismo formato que `oposiciones agenda --ics`
// (src/oposiciones/ics.py y agenda.py): mismo UID, título y aviso, para que importar desde la
// web y desde el CLI actualice los mismos eventos en vez de duplicarlos.

export interface Cierre {
  referencia: string;
  titulo: string;
  organismo: string | null;
  fecha: string; // YYYY-MM-DD
  estimado: boolean;
  url: string;
}

const AVISO_CIERRE = 3;

function escapar(t: string): string {
  return t.replace(/\\/g, "\\\\").replace(/;/g, "\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
}

// Líneas de más de 75 octetos se parten sin romper caracteres UTF-8 (RFC 5545, 3.1).
function plegar(linea: string): string[] {
  const enc = new TextEncoder();
  const partes: string[] = [];
  let actual = "";
  for (const ch of linea) {
    const limite = partes.length === 0 ? 75 : 74;
    if (enc.encode(actual + ch).length > limite) {
      partes.push(actual);
      actual = ch;
    } else {
      actual += ch;
    }
  }
  partes.push(actual);
  return [partes[0], ...partes.slice(1).map((p) => " " + p)];
}

const compacta = (iso: string) => iso.replaceAll("-", "");
function diaSiguiente(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

export function calendarioIcs(cierres: Cierre[], nombre = "Oposiciones"): string {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const lineas = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//oposiciones-cli//agenda//ES",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    `X-WR-CALNAME:${escapar(nombre)}`,
    "X-WR-TIMEZONE:Europe/Madrid",
  ];
  const orden = [...cierres].sort((a, b) => a.fecha.localeCompare(b.fecha) || a.referencia.localeCompare(b.referencia));
  for (const c of orden) {
    const titulo = `Cierra plazo: ${c.titulo}`;
    const desc = [
      `Referencia: ${c.referencia}`,
      ...(c.organismo ? [`Organismo: ${c.organismo}`] : []),
      ...(c.estimado ? ["Fecha de cierre estimada: compruébala en las bases."] : []),
      "Comprueba siempre la convocatoria oficial.",
    ].join("\n");
    lineas.push(
      "BEGIN:VEVENT",
      `UID:${c.referencia}-cierre-${c.fecha}@oposiciones-cli`,
      `DTSTAMP:${stamp}`,
      `DTSTART;VALUE=DATE:${compacta(c.fecha)}`,
      `DTEND;VALUE=DATE:${compacta(diaSiguiente(c.fecha))}`,
      `SUMMARY:${escapar(titulo)}`,
      "TRANSP:TRANSPARENT",
      `DESCRIPTION:${escapar(desc)}`,
      `URL:${c.url}`,
      "BEGIN:VALARM",
      "ACTION:DISPLAY",
      `DESCRIPTION:${escapar(titulo)}`,
      `TRIGGER:-P${AVISO_CIERRE}D`,
      "END:VALARM",
      "END:VEVENT",
    );
  }
  lineas.push("END:VCALENDAR");
  return lineas.flatMap(plegar).join("\r\n") + "\r\n";
}
