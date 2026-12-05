# Fuentes de datos

## PAG: Buscador de convocatorias de empleo público

El **Punto de Acceso General** publica un buscador oficial de convocatorias de empleo público
que agrega administración estatal, autonómica y local.

- Página: <https://administracion.gob.es/empleopublico>
- Exportación: `https://administracion.gob.es/content/sling/endpoints/pag/front-elastic/empleo-elastic/exportar`
- Método: `POST` con `type=xml` y los parámetros de exportación.
- Formato: XML con un máximo de **10.000 registros**.
- TTL del índice: **12 horas**.

El endpoint de exportación **no está documentado**. El CLI lo aísla en
`providers/pag.py`; si cambia el formato, devuelve `api_changed` (código 7) y conserva la
última copia válida. No se hace scraping de las 17 boletines autonómicos: el PAG ya los agrega.

### Campos que se aprovechan

| Campo PAG | Uso |
| --- | --- |
| `referencia` / `id` | Identificador estable |
| `descripcion` | Título de la convocatoria |
| `organo` | Organismo convocante |
| `ambito` | NACIONAL, AUTONÓMICO, LOCAL, INTERNACIONAL |
| `comunidadautonoma`, `provincia` | Localización |
| `grupo`, `titulacion`, `idniveltitulacion` | Titulación y grupo orientativo |
| `cuerpo`, `seleccion`, `via` | Cuerpo, tipo de personal y acceso |
| `plazas`, `plazasconvocadas`, ... | Número de plazas y desglose |
| `plazos` | Inicio y fin de inscripción (puede haber varios) |
| `disposiciones` | Boletín, fecha y enlace a las bases |
| `requisitos`, `observaciones` | Texto orientativo |
| `pruebasselectivas`, `direccioninternet` | Enlaces útiles |
| `tipoconvocatoria` | CONVOCATORIA o BOLSA |

### Límites conocidos

- 10.000 registros por exportación; el histórico se queda en 2025-2026 aproximadamente.
- `provincia` solo suele venir en el ámbito local. Para autonómicas se usa `comunidadautonoma`.
- `requisitos` a menudo dice “Ver en la convocatoria”.
- `idniveltitulacion` no es el grupo A1/A2/B/C1/C2 oficial; la conversión es orientativa.
- Hay bolsas y contratación temporal mezcladas. Por defecto se filtran las bolsas.

## BOE: sumario y documento

El BOE ofrece una API de datos abiertos sin clave.

- Sumario diario: `https://www.boe.es/datosabiertos/api/boe/sumario/YYYYMMDD`
  con `Accept: application/json`.
- Documento XML: `https://www.boe.es/diario_boe/xml.php?id=BOE-A-...`
- Documento HTML: `https://www.boe.es/diario_boe/txt.php?id=BOE-A-...`

El CLI usa la sección **2B** (`II. Autoridades y personal. - B. Oposiciones y concursos`) para
verificar novedades y, sobre todo, para obtener el **texto oficial** de una convocatoria.

Cuando una ficha del PAG enlaza a un PDF del BOE, `analizar` prefiere el XML del BOE: es más
limpio y no requiere OCR. Para PDFs de boletines autonómicos se usa `pypdf` y extracción
determinista.

## Atribución y reutilización

- Punto de Acceso General, Administración General del Estado.
- Boletín Oficial del Estado, Agencia Estatal Boletín Oficial del Estado.

Este proyecto no redistribuye los datos: consulta las fuentes en cada ejecución y enlaza a la
convocatoria oficial. Revisa las condiciones de reutilización de cada boletín antes de
redistribuir. Proyecto no oficial.
