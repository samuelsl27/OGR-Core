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
- Tests: `test_no_default_author_v0237.py`, `test_report_extra_figures_v0237.py` y
  `test_water_level_annotation_v0237.py`, 23 casos. Contra la v0.2.36 fallan 21; los otros dos fijan
  que un autor guardado se conserva y que `ogr_core.__author__` no cambia.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**:
  - Tres tests suyos fijan lo de antes: `test_labels_spanish_v1321.py` y
    `test_annotations_drawn_v1330.py` piden un nombre y un caso dibujado para cada `AnnotationKind`, y
    `test_report_spanish_v1355.py` espera las filas «Author» y «Company».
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

