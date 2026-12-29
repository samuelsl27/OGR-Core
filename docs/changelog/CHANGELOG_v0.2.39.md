# OGR Core v0.2.39

**En curso, sin etiquetar.** El informe PDF puede llevar las dovelas de las superficies que se le den (D533
de OGR Slip2D). Ningún cálculo cambia.

## 0. Lo que se encontró

- **Dos tests de los trabajos en subproceso fallaban con el equipo cargado.** Salieron el 2026-12-29, con el
  procesador al 100 % por otros programas. Los dos defectos son de los tests; el código hace lo que dice.
  - `test_cancel_kills_the_child_and_everything_it_started` esperaba a que existiera el archivo con el número
    del proceso nieto y lo leía enseguida. Un archivo existe antes de tener contenido: leyéndolo en cuanto
    aparece, sale vacío 434 veces de 5900. `Job.pids()` lee uno igual y ya lo tenía previsto.
  - `test_a_change_of_phase_is_written_inside_the_throttle` exige que no se pierda ninguna fase, pero esperaba
    con `Job.wait`, que lee `progress.json` diez veces por segundo. En Windows, un avance que coincide con una
    lectura se descarta a propósito. Con un padre que lee sin pausa pierden una fase 49 trabajos de 71; sin
    nadie leyendo, 0 de 70.
- **El tercer grupo de ensayos del ancla helicoidal no es firme**: corregido en el texto de
  `helical_anchor.py` y en `CHANGELOG_v0.2.38.md`, sección 0.
- **El informe solo sabía escribir las dovelas del mínimo global de cada método.** Un círculo publicado,
  metido como superficie del usuario, no tenía tabla (pedido de OGR Slip2D, su D533).
- **La línea de agua tachaba el texto del símbolo ▽** (D530 de OGR Slip2D). Iba centrado en la altura de la
  punta del triángulo, que está sobre la línea. Solo le pasa a un ▽ con texto.

## 1. Qué cambia

- `generate_report(..., surfaces=[(rótulo, evaluación)])`: una sección nueva, «Slice Data of Chosen
  Surfaces», detrás de la del mínimo global, con una tabla por superficie en el orden dado y, si es de Sarma,
  las caras de sus cuñas. Las dos secciones escriben sus tablas con la misma función.
  - El rótulo lo da el programa, ya en el idioma del lector y con su número; el núcleo lo escapa.
  - Una superficie sin dovelas lleva su rótulo y una línea que lo dice.
  - Sin el parámetro, o con una lista vacía, el PDF es el de antes byte a byte, salvo la fecha.
- `tests/test_report_chosen_surfaces_v0239.py`: 9 casos.
- **El texto del ▽ va a la derecha del triángulo y entero por encima de la línea.** Es un `place` nuevo de
  `Label`, `"above_right"`, con su distancia en `ogr_core.annotations.drawing.ABOVE_RIGHT_PX` (píxeles, hacia la
  derecha y hacia arriba). El DXF lo coloca igual. `"beside"` no cambia: lo usan las cotas.
- `tests/test_api_jobs_v029.py`: `_number_in` espera al número y no al archivo. Escribirlo aparte y renombrarlo
  no servía: en Windows, abrir el archivo justo durante el cambio de nombre da `PermissionError`.
- `tests/test_api_job_progress_v029.py`: ese test espera al proceso sin leer su avance.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: pasar `surfaces` desde su ventana y desde `report_generate`, y el español de los dos textos
  nuevos. Sin pasarlo, su informe no cambia.
- **OGR Slip2D**: añadir `"above_right"` a `_label` (`ogr_gui/canvas/annotation_items.py`) y a `_PLACES`
  (`ogr_api/render_annotations.py`), **en el mismo commit que suba la fijación**: los dos tratan un `place` que no
  conocen como `"at"`, que pone el texto debajo de la línea. En el lienzo la y va hacia abajo: con
  `(dx, dy) = ABOVE_RIGHT_PX`, el texto va a `(dx, −alto − dy)`.
- **OGR FEM2D**: nada.

| Dónde | Valor | Inglés |
|---|---|---|
| Título de sección del informe | nuevo | Slice Data of Chosen Surfaces |
| Superficie sin dovelas | nuevo | This surface could not be divided into slices. |

## 3. Pruebas

- **El PDF de antes**, con la fecha fija: idéntico byte a byte al de `680298f` sin el parámetro, con `None` y con
  `[]`, en dos modelos del banco calculados por OGR Slip2D `1bebcc38` (el problema 44 del manual 02, con Janbu
  y Spencer, y el 3 del manual de Sarma, con Bishop y Sarma).
- **El círculo publicado del problema 44** (centro −2,859, 9,936, radio 10,283), como superficie del usuario:
  Janbu da 0,9210 y el manual publica 0,921. Su tabla sale en el informe con sus 30 dovelas.
- **Los tests distinguen**: con el orden al revés, con la tabla del mínimo, sin las caras, sin mirar si hay
  dovelas o sin escapar el rótulo, falla al menos uno.
- **La suite entera** con este cambio, `--jobs 8` (Windows): 1660 de 1660, código 0, sin fugas. Las de los dos
  programas se corren antes de etiquetar.
