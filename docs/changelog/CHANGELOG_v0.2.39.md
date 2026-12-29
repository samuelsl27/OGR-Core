# OGR Core v0.2.39

**Seis pedidos de OGR Slip2D.** El informe PDF puede llevar las dovelas de las superficies que se le den, el texto
del ▽ ya no queda tachado, el exceso de presión puede leer la media de la carga repartida sobre la dovela y hay un
ajuste nuevo para la superficie crítica que se publica; además, se quitan nombres comerciales y frases copiadas.

Ningún cálculo cambia por subir la fijación: la media solo se usa si el programa da el intervalo de la dovela, y el
ajuste nuevo está apagado y lo aplica el programa.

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
- **El exceso de presión leía la carga repartida en el centro de la dovela** (D538 de OGR Slip2D). Una carga que
  acaba dentro de la dovela contaba entera o no contaba, mientras que el peso de la dovela lleva desde la v0.1.565 de
  Slip2D la carga integrada: con B̄ = 1, la carga movía σ′v en esa dovela. Slip2D lo corregía por su lado.
- **El guardián de nombres comerciales no veía todo el repositorio** (D535 de OGR Slip2D): solo leía los `.py`, y su
  patrón no conocía las extensiones de los archivos de la referencia, las carpetas del banco ni otros programas.
  El de Slip2D, puesto aquí, encontró 12 líneas en dos changelogs, dos tests y `project/settings.py`; esta última
  no estaba en el pedido.
- **Había frases copiadas de la documentación de la referencia** (D575 de OGR Slip2D), que el `AGENTS.md` prohíbe: 50
  coincidencias de nueve palabras o más en 19 archivos, contando títulos de artículos.
- **`ground_surface` toma como terreno un costado del modelo que no sea exactamente vertical** (D491 de OGR Slip2D).
  Decisión de la propietaria (2026-12-29): se deja así y se documenta. Lo medido, con Slip2D `1bebcc38`:
  - De 561 modelos del banco, 10 tienen un costado así: los problemas 34, 38 y 105 del manual 02 y el 3 del de
    Sarma, con un desvío dx/dy de 0,0003 a 0,019. Ningún otro modelo tiene uno entre 0,019 y 0,2.
  - Se quitaron del perfil con un umbral de 0,02 en ocho de los diez, con uno o dos métodos por modelo. El factor
    solo cambia en el 105, con Bishop: 0,98975 → 0,98769 y 0,99223 → 1,01501. La superficie de 0,99223 no toca
    ningún costado, así que el cambio parece del camino de la búsqueda y no del terreno.
  - En contra de cambiarlo: un muro casi vertical en el borde del modelo dejaría de ser terreno.
- **Matar un trabajo tarda unos 2 s en un Windows muy cargado de procesos, y un trabajo corto acaba antes.** Sin
  corregir: es de antes de esta versión. Salió con la suite de OGR FEM2D, el 2026-12-30, con 1387 procesos
  abiertos: `taskkill`, que es lo que usa `kill_tree`, tarda de 2,2 a 2,5 s (de 2,1 a 2,3 s sin `/T`). El trabajo
  dice entonces `state: done` y `killed: True` a la vez. No se ha medido con menos procesos.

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
- **`load_delta_sigma_v`, `delta_sigma_v_at` y `excess_at` aceptan `interval=(x_izq, x_der)`**, la dovela: cada
  carga repartida que crea exceso aporta la media de su presión vertical sobre ese intervalo, con su factor. La
  media es exacta, porque la carga es lineal. Sin `interval`, el número de antes.
- `tests/test_excess_load_mean_v0239.py`: 9 casos.
- **`AdvancedSettings.critical_includes_inadmissible`**, `False` por defecto (D492 de OGR Slip2D): si la superficie
  crítica que se publica es la más baja de las admisibles, como hasta ahora, o la de todas las válidas. **El núcleo
  solo lo guarda; no lo aplica.** Se escribe en el archivo solo cuando está activado, y un `.ogr` sin la clave se
  lee con `False`.
- `tests/test_critical_includes_inadmissible_v0239.py`: 5 casos. `test_p11d_settings_v0232.py` pedía que sus tres
  campos fueran los últimos; ahora pide que sigan en su sitio, porque este va detrás.
- **`tests/test_no_vendor_names_v10.py` lee todos los archivos de texto que git conoce, con su ruta**, con el patrón de
  OGR Slip2D y sin ninguna excepción. Las 12 líneas dicen ahora lo mismo sin el nombre.
- **Las frases copiadas, escritas con palabras propias**, en 13 archivos. Quedan la bibliografía, tres listas de
  nombres o números y dos textos de `PARAMETERS` que ve el usuario (`cohesion_change` de `builtin_models.py` y
  `tensile_capacity` de `helical_anchor.py`): los programas buscan su traducción por la frase inglesa.
- `ground_surface` dice en su docstring que los costados del modelo se dibujan verticales.
- `tests/test_api_jobs_v029.py`: `_number_in` espera al número y no al archivo. Escribirlo aparte y renombrarlo
  no servía: en Windows, abrir el archivo justo durante el cambio de nombre da `PermissionError`.
- `tests/test_api_job_progress_v029.py`: ese test espera al proceso sin leer su avance.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: pasar `surfaces` desde su ventana y desde `report_generate`, y el español de los dos textos
  nuevos. Sin pasarlo, su informe no cambia.
- **OGR Slip2D**: `"above_right"` en su lienzo y en su PNG. **Ya está**, en su `a287016b`, antes de subir la
  fijación. Al subirla puede leer `ABOVE_RIGHT_PX` directamente y quitar el `getattr`. Un programa que no conozca
  ese `place` lo trata como `"at"`, que pone el texto debajo de la línea: por eso su suite falló en la CI de las
  PR 139 a 142 hasta ese commit, con un solo test (`test_its_text_beside_it`).
- **OGR Slip2D**: pasar a `excess_at` el intervalo de la dovela (sus dos bordes, no el centro y el ancho) cuando
  `LOAD_BY_STRETCHES` está activo, y quitar `_excess_over_top`. **Las dos cosas en el mismo commit**: juntas
  contarían la corrección dos veces.
- **OGR Slip2D**: leer `critical_includes_inadmissible` en `SearchResult.critical`, con el test que demuestre que
  mueve el número (regla 7), y su control en la ventana. **En el mismo commit que suba la fijación**: su API ofrece
  los ajustes del núcleo por su nombre, así que un agente podría activarlo antes de que hiciera nada.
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
- **La media de la carga repartida, contra la corrección que hace hoy Slip2D** (`_excess_over_top`, `1bebcc38`), en
  18 000 dovelas con cargas al azar: 5275 tienen un borde de carga dentro y la diferencia mayor es de
  1,6·10⁻¹² kPa. En las demás, el número es el de antes bit a bit, y sin `interval`, en todas.
- **Los cambios de texto no mueven código**: el `ast` de los 15 `.py` tocados, sin sus docstrings, es el de antes; el
  guardián es el único que cambia. El nuevo, puesto sobre el árbol de antes, encuentra las 12 líneas; sobre el de
  ahora, ninguna.

**Las suites enteras** (regla 8), en Windows, el 2026-12-30. Los programas midieron `main` en `4a23d0e`
(`0.2.39.dev0`). Lo que se etiqueta tiene el mismo código: después solo cambian el número de versión y este
changelog.

| Qué | Resultado |
|---|---|
| Este repositorio, con el número 0.2.39 (`5fd1f36`), `--jobs 4` | 1675 de 1675, código 0, sin fugas |
| OGR Slip2D `a287016b` (fija `v0.2.38`), `--jobs 4 --dev-core` | 8652 casos: 8648 pasan, 0 fallos, 4 saltados, sin fugas, código 0 |
| OGR FEM2D `fea2c01` (0.0.188, fija `v0.2.36`), `--jobs 4 --dev-core` | 3055 casos: 3050 pasan, 5 fallos, sin fugas, código 1 |

**OGR Slip2D.** Se midió una copia limpia de su `main`. De los cuatro saltados, dos piden el banco de validación,
que no estaba junto a la copia: corridos aparte con sus dos modelos (problemas 91 y 111), pasan. Los otros dos son
de otro sistema y de otra versión de Python.

**OGR FEM2D.** Los cinco fallos cancelan un trabajo recién lanzado y lo encuentran ya terminado; la causa probable es
la de `taskkill`, en la sección 0. **No son de esta versión**: los mismos cinco fallan con la v0.2.36 instalada, tres
de tres veces con cada núcleo, y el código de los trabajos no ha cambiado desde entonces. Son
`test_without_grace_the_tree_is_killed`, `test_edited_while_meshing_and_cancelled`,
`test_meshes_through_the_job_and_cancels`, `test_a_shared_session_has_it_stopped_too` y
`test_asks_once_and_stops_it`.

**La CI.** Con el código de las PR 138 a 142 pasan, en Linux, la suite de este repositorio con Python 3.11, 3.12 y
3.13 y las de los dos programas enteras, y los conjuntos de procesos en Windows. En macOS pasan en `main` hasta la
PR 141; en la 142, que solo cambia textos y un test, GitHub no asignó máquina.
