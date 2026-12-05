# Análisis determinista de convocatorias

`oposiciones analizar` extrae datos de las bases sin usar un LLM. Para cada campo devuelve:

```json
{
  "valor": 4,
  "confianza": 0.9,
  "evidencia": "Cuatro plazas de Oficial/a de Vías Públicas y Obras..."
}
```

## Orden de preferencia

1. **XML del BOE** si la convocatoria tiene un `BOE-A-...` asociado. Es texto oficial y limpio.
2. **PDF** de la convocatoria (ruta local o URL) con `pypdf`.
3. **Ficha del PAG** como respaldo para plazas, organismo, titulación y grupo.

## Campos

| Campo | Cómo se obtiene |
| --- | --- |
| `organismo` | Ficha del PAG o primera mención de Ayuntamiento, Consejería, Universidad... |
| `plazas` | “N plazas” o “cuatro plazas”, priorizando la frase que convoca (“se convocan”, “proveer”) sobre reservas y cupos; luego “convocar N”, ficha del PAG y, como último recurso, una frase de reserva |
| `plazo` | “N días hábiles/naturales”, “N meses” o “hasta el ... de ... de ...”. Los meses no se pasan a días: se devuelve `meses` con `dias: null` y `tipo: "fecha a fecha"` (art. 30.4 Ley 39/2015) |
| `grupo` | “grupo/subgrupo X” en el texto; si no, ficha del PAG; si no, A1/A2/C1/C2 suelto; si no, inferido de la titulación. Una “B” sin “grupo” delante nunca cuenta |
| `titulacion` | La frase con más señales de titulación (“título”, “titulación”, “graduado”, “bachiller”...); a igualdad, la primera. Se descartan el permiso de conducir, certificados, el nombre de la plaza y la documentación a aportar. Si no hay ninguna, ficha del PAG |
| `tasa` | “tasa” o “derechos de examen” + importe en euros. `valor` es un número (`15.5`), interpretado en formato español (“1.234,56” → `1234.56`, “30 €” → `30.0`); la evidencia es la frase completa |
| `requisitos` | Frases con nacionalidad, edad, titulación, habilitación, experiencia... |
| `pruebas` | Frases con fase de oposición, concurso-oposición, ejercicio, entrevista... |
| `observaciones` | Frases con “observaciones”, “nota informativa” o “advertencia” |
| `temario` | Número de temas del programa de las bases, por bloques. Ver abajo |

## Confianza

- `0.9`: patrón muy específico en el texto.
- `0.85`: grupo con contexto (“subgrupo A1”).
- `0.8`: patrón razonable, dato del BOE o grupo de la ficha del PAG.
- `0.7`: plazo expresado en meses.
- `0.6`: inferencia, código de grupo suelto o dato de la ficha del PAG.
- `0.55`: grupo inferido solo por la titulación.
- `0.4`: plazas tomadas de una frase de reserva o cupo (no hay nada mejor).

La confianza es orientativa. La evidencia permite comprobar la frase exacta.

## Temario

`temario` es `null` si el texto no incluye el programa (concursos, interinidades, o anuncios
del BOE que remiten a las bases de otro boletín; en ese caso un aviso dice en cuál).

```json
{
  "temas": 50,
  "programa": "Enfermero/a",
  "bloques": [
    {"titulo": "Temas comunes", "desde": 1, "hasta": 11, "temas": 11},
    {"titulo": "Enfermero/a", "desde": 12, "hasta": 50, "temas": 39}
  ],
  "opciones": [{"programa": "Enfermero/a", "temas": 50}, {"programa": "Logopeda", "temas": 50}],
  "a_elegir": false,
  "confianza": 0.8,
  "evidencia": "Temas comunes: Tema 1. El derecho a la protección de la salud..."
}
```

Se reconocen tres formatos:

- **Programa único**, con bloques que pueden reiniciar la numeración (“Materias comunes”,
  “A) Materias transversales”): `temas` es la suma.
- **Áreas a elegir por el aspirante** (“B) Área temática…”, “C) Área temática…”):
  `a_elegir: true`. Si todas suman lo mismo, `temas` es ese número; si no, `temas` es `null`
  y `rango` da el mínimo y el máximo.
- **Varias plazas en un mismo documento** (temas comunes y, por categoría, específicos):
  analizando por `--referencia` se elige el programa de la plaza por su título y grupo
  (`programa`). Si no se puede elegir con seguridad, `temas` es `null`, `rango` da el mínimo
  y el máximo y `opciones` lista los programas.

Confianza: `0.9` con “Tema N”, `0.75` con numeración simple (“1.”, “1.-”), `0.8` como máximo si
se ha elegido un programa entre varios, y `0.15` menos si la numeración tiene saltos.

## Limitaciones

- PDFs escaneados sin capa de texto: no hay OCR. El comando avisa.
- BOE publica a veces solo un anuncio que remite a las bases del boletín autonómico. En ese caso
  el texto no contiene todos los requisitos; usa el enlace oficial.
- Las heurísticas no sustituyen la lectura de las bases.
- No se guarda el PDF completo en el repositorio; solo se cachea localmente.

## Ejemplos

```bash
oposiciones analizar --referencia 223601
oposiciones analizar --pdf ./bases.pdf --texto
oposiciones analizar --pdf https://www.boe.es/boe/dias/2026/12/04/pdfs/BOE-A-2026-25516.pdf
oposiciones analizar --referencia 223601 --guardar
```
