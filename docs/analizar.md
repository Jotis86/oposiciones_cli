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
| `plazas` | Con `--referencia`, **las de la ficha del PAG** (un mismo anuncio del BOE suele convocar varias categorías y el texto no dice cuál es la de esta referencia); el texto sirve de evidencia si da el mismo número. Sin ficha: “cubrir/proveer N plazas” > “se convocan” > frase neutra, con miles (“1.700”) y números compuestos (“sesenta y cuatro”); se ignoran frases como “titular de una plaza” |
| `plazo` | Frases sobre la presentación de solicitudes (mirando también la anterior: “Plazo de presentación:” / “Quince días hábiles…”), con “veinte (20) días”. Se descartan los plazos de reclamaciones, subsanación, renuncias o recursos, y “al menos un mes” de requisitos. Los meses no se pasan a días: `meses` con `dias: null` y `tipo: "fecha a fecha"` (art. 30.4 Ley 39/2015). Con ficha, si el texto no lo da, el plazo descrito en la ficha del PAG |
| `grupo` | “grupo/subgrupo X” en el texto, sin las frases sobre el grupo **de origen** de la promoción interna. Con ficha: primero las frases que nombran la plaza; si el texto da otro grupo, manda la ficha (salvo un B explícito, que el PAG no distingue de C1). Un código suelto solo cuenta en frases sobre la plaza, nunca en listas de idiomas (“Nivel Avanzado C1”). Una “B” sin “grupo” delante nunca cuenta |
| `titulacion` | La frase con más señales de titulación (“título”, “titulación”, “graduado”, “bachiller”...); a igualdad, la primera. Se descartan el permiso de conducir, certificados, el nombre de la plaza y la documentación a aportar. Si no hay ninguna, ficha del PAG |
| `tasa` | “tasa” o “derechos de examen” + importe en euros. `valor` es un número (`15.5`), interpretado en formato español (“1.234,56” → `1234.56`, “30 €” → `30.0`); la evidencia es la frase completa. En las convocatorias del Estado con plazas de varios grupos, `valor` es `null` y `por_grupo` da la de cada uno (`libre` e `interna`) |
| `requisitos` | Frases con nacionalidad, edad, titulación, habilitación, experiencia... |
| `pruebas` | Frases con fase de oposición, concurso-oposición, ejercicio, entrevista... |
| `observaciones` | Frases con “observaciones”, “nota informativa” o “advertencia” |
| `temario` | Número de temas del programa de las bases, por bloques. Ver abajo |

## Precisión medida

Auditoría con 50 convocatorias reales del BOE (diciembre de 2026) y control con otras 30 que
no se usaron para ajustar las reglas. Se repite con `./scripts/auditar.sh` (los casos están en
`tests/auditoria/casos.json`; los textos se descargan del BOE la primera vez):

| Campo | Con `--referencia` | Sin ficha (`--pdf`), documentos de una plaza |
| --- | --- | --- |
| Plazas | 80/80 coinciden con el PAG | 31/38 correctas, 6 `null`, 1 dudosa |
| Grupo | 80/80 | 13/38 correctas, 25 `null`, 0 errores |
| Plazo | sin errores; `null` solo cuando el texto no lo da | — |
| Temario | 17 temarios revisados a mano, 17 correctos | — |

`null` es preferible a un dato inventado: la herramienta avisa y remite a las bases.

## Confianza

- `0.95`: plazas de la ficha del PAG confirmadas por el texto.
- `0.9`: patrón muy específico en el texto, plazas de la ficha o grupo en la frase de la plaza.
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
oposiciones analizar --referencia 223601                  # referencia del PAG
oposiciones analizar --referencia BOE-A-2026-25610        # ID del BOE
oposiciones analizar --pdf ./bases.pdf --texto
oposiciones analizar --pdf https://www.boe.es/boe/dias/2026/12/04/pdfs/BOE-A-2026-25516.pdf
oposiciones analizar --referencia 223601 --guardar
```
