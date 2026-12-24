# Fuentes de datos

El índice combina el **sumario diario del BOE** (convocatorias de los últimos 45 días, el mismo
día de su publicación) y la **exportación del PAG** (datos estructurados). La primera vez solo
se lee la última semana; `actualizar` completa los 45 días. Ver el apartado «Fuentes y
actualidad» del README para la cobertura medida.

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
última copia válida.

El buscador del PAG admite filtros que la exportación respeta (`pag_tipoPlazo=1` para plazo
abierto, `pag_ambito`, `pag_fecha`); `pag_sort` ordena por **referencia**, no por fecha. En
diciembre de 2026 el PAG tenía 337 convocatorias abiertas en total: la exportación no oculta
nada, la fuente es incompleta, sobre todo en el ámbito local.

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

- 10.000 registros por exportación, ordenados por referencia; el histórico llega a 2023.
- Cobertura local baja: alrededor del 16 % de las convocatorias locales anunciadas en el BOE.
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
incorporar las convocatorias nuevas al índice (`providers/boe_convocatorias.py`), para
`seguir` (también la 2A) y para obtener el **texto oficial** de una convocatoria.

Se consideran convocatorias nuevas los anuncios «referente a la convocatoria para proveer»,
«por la que se convoca proceso selectivo / pruebas selectivas» y «por la que se publica la
convocatoria del proceso selectivo»; se descartan correcciones, relaciones de un proceso en
marcha y provisiones de puestos entre funcionarios (libre designación, concurso de méritos,
traslados). Tampoco entran los concursos de acceso a cuerpos docentes universitarios (exigen
acreditación previa y el PAG tampoco los recoge). El
cierre se estima con `plazos.cierre_estimado` (días hábiles o naturales) o
`plazos.cierre_estimado_meses` (plazos en meses, de fecha a fecha) y se marca como estimado. Los domingos no hay
BOE (la API responde 404).

El organismo sale del título («…del Ayuntamiento de Utebo (Zaragoza), referente a…»), y la
provincia, del paréntesis o, si no lo hay, del nombre del organismo («Ayuntamiento de
Palencia»). En las universidades autonómicas, la comunidad sale del nombre («Universidad de
Granada» → Andalucía) y la provincia queda vacía, como en las fichas no locales del PAG; la UNED
y la UIMP son estatales. Si el anuncio no dice plazas, grupo o provincia, el campo queda vacío: no se
deduce por parecido. La excepción es el grupo, cuando lo fija una norma (`providers/grupos.py`: ley
autonómica de Policía Local o bomberos, título de la profesión, tasa de examen del Estado) o cuando el anuncio cita la escala y
subescala de la plaza («perteneciente a la escala de Administración General, subescala
Auxiliar»): la ley fija su grupo y se guarda con `grupo_origen: "subescala"` y la frase como
evidencia (`providers/boe_convocatorias.grupo_por_subescala`). Se deduce plaza por plaza: una
plaza laboral o de oficios no se lleva el grupo de las demás (`grupo_incompleto`).

Un día que falla no impide leer los demás; un cambio de formato o un bloqueo sí cortan la
lectura.

### Cómo se deduce el grupo

El grupo casi nunca aparece en el anuncio, pero sí la escala y subescala de la plaza, y en la
Administración local la ley fija su grupo (TRRL, arts. 169-172):

| Escala y subescala | Grupo |
| --- | --- |
| Administración General, Técnica | A1 |
| Administración General, Gestión | A2 |
| Administración General, Administrativa | C1 |
| Administración General, Auxiliar | C2 |
| Administración General, Subalterna | Agrupaciones profesionales (sin titulación) |
| Administración Especial, Técnica, clase Superior | A1 |
| Administración Especial, Técnica, clase Media | A2 |

- **Policía Local y bomberos**: lo fija la ley de cada comunidad (`grupo_origen: "ley"`).
- **Técnica sin clase**: el título de la profesión (Médico A1, Trabajador Social A2).
- **Estatales**: la tasa de examen, que depende del grupo (`grupo_origen: "tasa"`), o el inmediato superior
  al que se exige para la promoción interna (`"promocion"`).
- **No se deduce** en cometidos especiales ni oficios, en la clase Auxiliar de la Técnica (puede ser B o
  C1), ni cuando la clase contradice la subescala y el nombre del puesto no lo aclara. El personal
  laboral no tiene grupo (`laboral: true`).

Se mira plaza por plaza. Si un anuncio tiene plazas de varios grupos, o algunas con grupo y otras sin él,
`grupo_codigo` queda vacío, `grupos` lista los conocidos y `grupo_incompleto: true` avisa de que falta
alguno. Los filtros la encuentran por cualquiera de los conocidos y, con `--incluir-sin-grupo`, también
por los que faltan.

### Auditoría de las fichas

La precisión de estas fichas se mide con `./scripts/auditar.sh` y
`tests/auditoria/boe_fichas.json`: 205 anuncios. Los 147 primeros son los 116
de la semana del 28 de noviembre al 5 de diciembre de 2026 (30 de ajuste, 14 de control y 72
revisados uno a uno), 25 de control elegidos al azar entre los 38 días anteriores y 6 de
formatos poco frecuentes (oposiciones docentes de comunidades, organismos dependientes,
comunidad entre paréntesis). Esa misma semana se revisó el filtro de entrada con los 256
anuncios de la sección II.B, y los 45 días con la vigilancia (23 descartes dudosos revisados:
3 eran convocatorias perdidas, el resto no eran de acceso).

Formatos que se reconocen, además de la plantilla local:

- Plazo que cuenta desde otro boletín («…desde el siguiente al de la publicación en el «Diari
  Oficial de la Generalitat de Catalunya»»): se busca la fecha de ese boletín en el texto
  (««…» número 199, de 19 de octubre de 2026», ««…» de fecha 23 de noviembre»). Si no está, no
  se estima el cierre (`plazo_desde: null`). «La última publicación» se cuenta desde el BOE.
- Plazo con fechas («del 28 de octubre al 16 de noviembre de 2026», «comprendido entre los días
  19 de noviembre y 18 de diciembre 2026»): se usan tal cual y no se marcan como estimadas.
- Total de plazas («El número de plazas convocadas es de 722», «se convocan 222 plazas»), por
  delante de los números por cuerpo.
- Grupo que dice el anuncio: solo si es explícito («grupo A, subgrupo A1»), con todos los que
  encadene («subgrupo A1 (…) y A2 (…)»). No se usa el deducido de la titulación.
- Reapertura de plazo por rectificación de las bases: se marca (`raw.reapertura`); un aviso de
  rectificación sin plazo nuevo no se incorpora.

Entre auditorías, cada actualización guarda en el índice (`meta.boe_calidad`) cuántas fichas
se quedaron sin cada dato y qué anuncios descartados parecen convocatorias
(`boe_convocatorias.calidad`, `descarte_dudoso` y `alertas`). `estado` lo muestra y
`actualizar` avisa si algo pasa del umbral. Un descarte dudoso se resuelve añadiendo su fórmula
a `_NUEVA` (si es una convocatoria), a `_NO_NUEVA` (si no lo es) o a `_EXCLUIDA` (si se decide
dejarla fuera), con un test y, si es una convocatoria, un caso en la auditoría.

Cuando una ficha del PAG enlaza a un PDF del BOE, `analizar` prefiere el XML del BOE: es más
limpio y no requiere OCR. Para PDFs de boletines autonómicos se usa `pypdf` y extracción
determinista.

## DOG: Diario Oficial de Galicia

Solo para `exportar --con-doga` (lo que publica la web); no entra en el índice del CLI.

- Sección «IV. Oposiciones y concursos» de cada día y los anuncios de convocatoria, en castellano y en HTML
  (`robots.txt` pide no recorrer los PDF). 45 días, con caché.
- Entran las convocatorias de acceso de la Xunta y del Servicio Gallego de Salud. No entran bolsas, listas ni
  traslados, ni las de ayuntamientos, universidades y Policía Local, que ya salen del BOE.
- Correcciones: se emparejan por la fecha de la resolución, la del DOG que citan y el título. Si hay duda, solo se avisa.
- El [aviso legal de la Xunta](https://www.xunta.gal/aviso-legal-do-portal-da-xunta) permite reutilizarlo citando la
  fuente y sin desnaturalizar el contenido.

## Castilla y León: datos abiertos de empleo público

Solo para `exportar --con-cyl` (lo que publica la web); no entra en el índice del CLI.

- Un CSV diario con todas las convocatorias: plazas por turno, tasa y plazo con sus dos fechas (no son estimadas).
- Entran las de ingreso libre y promoción interna. No entran bolsas, interinidades ni pruebas para quien ya tiene el puesto.
- El reparto por turnos solo se da si suma el total. El grupo de los funcionarios sale del de la tasa (A, B, C y D son
  A1, A2, C1 y C2: disposición transitoria tercera del Estatuto Básico, BOE-A-2015-11719). El personal laboral no tiene.
- No dice la titulación ni el temario. Están en PDF que el `robots.txt` pide no recorrer, igual que los anuncios del
  BOCYL: no se leen, y se enlaza a la ficha oficial.
- La titulación del personal laboral sale de su convenio colectivo (Resolución de 19 de junio de 2023, anexos), categoría
  por categoría, y solo si el grupo coincide. La ficha avisa de que las bases pueden concretar más.
- Licencia CC BY 4.0, según el [conjunto de datos](https://datosabiertos.jcyl.es/web/jcyl/set/es/sector-publico/convocatoriaspublicas/1284165772128)
  y los [términos de uso](https://datosabiertos.jcyl.es/web/es/catalogo-datos/terminos.html): hay que citar la fuente.

## Boletín Oficial del País Vasco (BOPV)

Solo para `exportar --con-bopv` (lo que publica la web); no entra en el índice del CLI.

- API de [Open Data Euskadi](https://opendata.euskadi.eus/api-bopv/?api=bopv), sin clave: los anuncios de cada mes, con su texto.
- Entran las convocatorias del Gobierno Vasco, sus organismos y Osakidetza. No entran bolsas, listas, jefaturas ni
  traslados. Las de maestros y profesores se quedan fuera porque también salen en el BOE.
- Una ficha por escala cuando la orden trae un anexo para cada una. Las tablas no vienen en la API («Véase el .PDF»):
  si la titulación está en una, queda vacía.
- Grupo: el de Osakidetza lo dice junto a la tasa; el del Gobierno Vasco lo fija su cuerpo (Ley 7/2021, arts. 9 y 10,
  BOE-A-2021-20732). Los cuerpos penitenciarios son de otra ley y se quedan sin grupo.
- Cambios: se emparejan por la fecha de la orden que citan y su título. Se avisa y se enlaza; si abren otro plazo, se usa
  ese, y si tocan las plazas, dejan de darse. Si la convocatoria es más antigua que lo leído, sale una ficha con el plazo nuevo.
- Licencia CC BY 4.0, según el [conjunto de datos](https://datos.gob.es/es/catalogo/a16003011-publicaciones-del-boletin-oficial-del-pais-vasco-desde-el-ano-2008).

## Boletín Oficial de la Junta de Andalucía (BOJA)

Solo para `exportar --con-boja` (lo que publica la web); no entra en el índice del CLI.

- API de datos abiertos, sin clave: el calendario del año, los títulos de cada día y el texto de un anuncio. Se pide de día
  en día, porque al pasar páginas de varios repite unos anuncios y se salta otros; un día sin boletín responde con un error.
- Entran las convocatorias de la Junta, sus agencias y empresas, el Parlamento y la Cámara de Cuentas. No entran bolsas, listas,
  traslados, jefaturas, puestos directivos ni lo reservado a la plantilla de una agencia. Los cuerpos docentes, tampoco.
- Una ficha por fila de la tabla de plazas. La segunda tabla, de plazas adicionales, no se suma: son para otro momento del proceso.
- Grupo: el del código del cuerpo (`A2.2010` es A2). El personal laboral no lo tiene.
- Cierre: solo se estima si el plazo cuenta desde el BOJA. Si cuenta desde la web de una agencia, queda sin fecha y se copia la frase.
- Cambios: se emparejan por la fecha de la resolución que citan y su título. Los que solo cambian la comisión no se cuentan.
- Licencia CC BY 4.0, según el [conjunto de datos](https://www.juntadeandalucia.es/datosabiertos/portal/dataset/boja-disposiciones-del-ano-2026).

## Atribución y reutilización

- Punto de Acceso General, Administración General del Estado.
- Boletín Oficial del Estado, Agencia Estatal Boletín Oficial del Estado.
- Diario Oficial de Galicia, Xunta de Galicia (solo en la web).
- Junta de Castilla y León, datos abiertos (solo en la web).
- Boletín Oficial del País Vasco, Open Data Euskadi (solo en la web).
- Boletín Oficial de la Junta de Andalucía, datos abiertos (solo en la web).

El programa de terminal no redistribuye los datos: consulta las fuentes en cada ejecución y enlaza a la
convocatoria oficial. La web sí publica fichas hechas con datos del BOE, cuya licencia lo permite citando la
fuente («Basado en datos de la Agencia Estatal Boletín Oficial del Estado»), del Diario Oficial de Galicia,
de los datos abiertos de Castilla y León y de los boletines del País Vasco y de Andalucía. Del PAG, que no concede
licencia expresa, no publica ningún dato: solo lo usa para localizar anuncios del BOE y para dejar vacías
las plazas o el grupo que no cuadran. Revisa las condiciones de reutilización de cada boletín antes de
redistribuir. Proyecto no oficial.
