# OGR Core v0.2.37

**Tres pedidos de OGR Slip2D (sus fichas D529 y D530, aprobados por la propietaria el 2026-12-28): un
proyecto nuevo nace sin autor, el informe acepta figuras con su propio pie y la capa de anotaciones
tiene el símbolo ▽ del nivel de agua.**

Son cambios compatibles: ninguna firma pierde nada y un `.ogr` guardado se lee igual. Hay dos
consecuencias que conviene saber:

- **Un archivo sin la clave `author` se lee ahora sin autor.** Se leía con el nombre del autor del
  programa. Uno que la lleva conserva lo que dice, también «Samuel Sáez López», y la clave se sigue
  escribiendo.
- **Un programa con un núcleo anterior no abre un `.ogr` que lleve un ▽**: rechaza el valor
  `water_level` y dice cuál es. Lo aceptó la propietaria. Un proyecto sin ▽ no cambia.

## 0. Lo que se encontró

- **Todo proyecto nuevo salía firmado por otra persona.** `ProjectSummary.author` nacía con el nombre
  del autor del programa, que llegaba al informe de cualquier usuario y a los metadatos del PDF. La
  v0.2.36 quitó la empresa y dejó esto.
- **El informe leía como marcas lo que escribe el usuario.** En el título, el autor y la empresa,
  «Pérez & Hijos <SL>» salía «Pérez & Hijos», «R&D» salía «R&D;», y «A <b>x» daba `ValueError` y
  dejaba sin informe. **El nombre de una carga, que sale con una norma de diseño, tenía el mismo
  fallo**; no estaba en el pedido.
- **Una figura más alta que el marco de la página** hace que reportlab lance `LayoutError`.
- **El título de una sección se queda solo al pie de la página anterior** si lo que le sigue es un
  `KeepTogether`: dentro del bloque que forma con el título, pide una altura sin fin y el bloque
  nunca cabe. Le pasa hoy a «Critical Surface by Method» cuando la figura no cabe en lo que queda de
  página. La sección nueva no lo usa.
- **NumPy 2.6.0 dejó la CI en rojo el día en que salió (2026-12-28).** Al importar `numpy.testing`, y
  SciPy lo importa, crea una marca `pytest.mark.xfail` si encuentra un `pytest`; encontraba el simulado
  del runner, que no tenía `mark`. Fallaron 65 tests con Python 3.12 y otros tantos con 3.13. Solo
  afecta a quien corre los tests con el runner.

Quedan sin tocar, porque el informe sin las figuras nuevas tenía que salir igual: ese título de
«Critical Surface by Method» y el `LayoutError` de una figura muy alta en `figures`.

## 1. Qué cambia

- `ogr_core/project/settings.py`: `ProjectSummary.author` es `""`.
- `ogr_core/report/report_generator.py`:
  - La fila del autor o de la empresa no sale si está vacía o son espacios. Antes salía «—».
  - El título, el autor, la empresa y el nombre de una carga se imprimen tal cual se escribieron.
  - `generate_report(..., extra_figures=None)`, lista de `(pie, bytes del PNG)`: la sección
    «Interpretation Views», después de «Critical Surface by Method» y antes de «Valid / Invalid
    Surfaces». Una figura por entrada, en su orden, al ancho de la página y con su pie encima. Una alta
    se reduce, sin deformarse, hasta caber en una página con el título y el pie. Un pie vacío no se
    imprime. Sin figuras no hay sección.
- `ogr_core/annotations/`: `AnnotationKind.WATER_LEVEL` (`"water_level"`), de un punto, la punta del
  triángulo. No es cerrada ni convertible en contorno, y el cálculo no la lee. En `drawing.py`,
  `WATER_LEVEL_PX = 12.0`, `Mark("water_level", punto)` y `water_level_strokes(size)`, la forma escrita
  una sola vez para los tres dibujos; con texto, `Label(texto, punto, "beside")`.
- `ogr_core/dxf/annotation_export.py`: el ▽ son tres `LWPOLYLINE` en línea continua y sin relleno, y su
  `TEXT`.
- `ogr_core/testing/runner.py`: el `pytest` simulado tiene `mark` con solo `xfail`, que se puede crear,
  como hace NumPy, y da error si un test lo usa: el runner no tiene fallos esperados. Cualquier otra
  marca sigue siendo un `AttributeError`. Su test, `test_runner_mark_v0237.py`, 4 casos.
- Tests de los tres pedidos: `test_no_default_author_v0237.py`, `test_report_extra_figures_v0237.py` y
  `test_water_level_annotation_v0237.py`, 23 casos. Contra la v0.2.36 fallan 21; los otros dos fijan
  que un autor guardado se conserva y que `ogr_core.__author__` no cambia.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **Los dos programas**: subir la fijación. La CI de cada uno usa el runner del núcleo que fija, y uno
  anterior a este falla con NumPy 2.6.
- **OGR Slip2D**:
  - Cuatro tests suyos fijan lo de antes. `test_labels_spanish_v1321.py` y
    `test_annotations_drawn_v1330.py` piden un nombre y un caso dibujado para cada `AnnotationKind`:
    se adaptan al subir la fijación. `test_report_spanish_v1355.py` espera las filas «Author» y
    «Company», y `test_report_global_minimums_v1447.py` mide la página con ellas: los dos ya firman su
    propio proyecto (`f6f7f667`) y pasan con los dos núcleos.
  - El ▽: su nombre en `ogr_gui/labels.py` y su español, y su dibujo en
    `ogr_gui/canvas/annotation_items.py` y `ogr_api/render_annotations.py`, con `water_level_strokes`.
    Hasta entonces los dos dibujan solo su texto.
  - `annotation_set` (`ogr_api/ops/annotation_ops.py`) ya acepta `kind="water_level"`, pero pide dos
    puntos (`_MIN_POINTS`) y rechaza el texto.
  - El español de «Interpretation Views», y pasar `extra_figures`.
- **OGR FEM2D**: nada. Tiene su propio resumen de proyecto y sus propios tipos de anotación. Importa un
  `.ogr` de Slip2D con el núcleo que fija, así que no abrirá uno con un ▽ hasta que suba a esta versión.
- **OGR GUI**: nada.

| Dónde | Valor | Inglés |
|---|---|---|
| Título de sección del informe | nuevo | Interpretation Views |

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite entera, `--jobs 8` (Windows, NumPy 2.5.5), con el número 0.2.37 | 1624 de 1624, código 0, sin fugas |

Los programas, en Windows, enteros, con `--jobs 4 --dev-core` (regla 8), contra `b82a0d2`, que lleva
los tres cambios (2026-12-28). El código es el de esta versión, salvo el número y el `mark` del runner,
que ningún test de los programas usa y que NumPy 2.5.5, la de este PC, no pide. Ninguna otra suite del
mismo programa corrió a la vez:

| Qué | Resultado |
|---|---|
| OGR Slip2D `f6f7f667` (fija `v0.2.36`) | 8580 casos: 8576 pasan, 2 fallos, 2 saltados, ninguna fuga, código 1 |
| OGR FEM2D `a32a5b7` (0.0.181, fija `v0.2.36`) | 2970 casos: 2968 pasan, 2 fallos, ninguna fuga, código 1 |

Los dos fallos de OGR Slip2D son los previstos en el apartado 2, los que piden el ▽ en el programa:
`test_annotations_drawn_v1330.py::test_the_thirteen_kinds` y
`test_labels_spanish_v1321.py::test_every_member_of_every_enum`.

Los dos de OGR FEM2D no vienen de esta versión: `test_edited_while_meshing_and_cancelled` y
`test_meshes_through_the_job_and_cancels`, en `test_api_mesh_job_v0014.py`, que cancelan un mallado y
esperan encontrarlo cancelado. Ese archivo solo falla igual tres de tres veces con el `v0.2.36` que
FEM2D fija y tres de tres con este núcleo. En la CI, en Linux, la suite de FEM2D pasa contra `b82a0d2`.
La causa está sin investigar; es para la sesión de FEM2D.
