# OGR Core v0.2.42

**Lo que quedaba del pedido de OGR FEM2D del 2026-12-17**: sus puntos 1, 2, 3, 5, 6, 7, 9, 10, 11 y 13. Todo lo nuevo
es opcional: sin pedirlo, nada cambia de resultado.

## 0. Lo que se encontró

- **El caudal a través de una sección no conserva el agua** (`flux_through_segment`). La velocidad de un triángulo
  lineal no es continua en sus lados. En una presa rectangular con superficie libre, dos verticales del mismo flujo
  difieren entre sí más de un 1 %, y OGR FEM2D midió hasta un 10 %. Las reacciones sí cierran. Un factor de
  permeabilidad por elemento no lo arregla: hay que calcular el caudal de otra manera.
- **Faer aportaría poco al flujo** (punto 11). En la presa no saturada, resolver el sistema es el 11 %, el 14 % y el
  19 % del tiempo con 1000, 9000 y 36 000 triángulos (0,04 de 0,32 s; 0,50 de 3,54 s; 2,87 de 15,38 s). El resto es
  Python: montar el sistema y las permeabilidades. Otro solver ahorraría, como mucho, esa parte.
- **El mallador (`quality_triangulation`) crece en proporción a la malla**: 0,05 s con 953 triángulos, 0,27 s con 3858,
  1,0 s con 15 454 y 3,1 s con 42 650, de 53 a 72 µs por triángulo. Ninguna función pasa del 10 % del tiempo. No hay un
  punto que arreglar, así que no se ha cambiado nada. Medido con otras suites corriendo en el mismo equipo: vale el
  reparto, no el reloj.
- **Leer las elipses por defecto rompía OGR FEM2D.** Le llegaban aplanadas sin que su informe de importación lo dijera,
  y dos de sus tests fallaban con el núcleo nuevo. Lo encontró su suite antes de publicar: ahora se piden.

## 1. Qué cambia

### Flujo

- **`SeepageSolver(conductivity_factor=[...])`** (punto 2): un número mayor que cero por elemento, que multiplica su
  conductividad además de la permeabilidad relativa del material. No toca el almacenamiento. El `kr` del resultado es
  el producto de los dos.
- **`discharge_across(result, x0, y0, x1, y1)`** (punto 2): el agua que cruza una sección recta, con el flujo
  consistente de Galerkin (Hughes, Engel, Mazzei y Larson 2000, *J. Comput. Phys.* 163, 467-488). De contorno a
  contorno coincide con las reacciones. `flux_through_segment` no cambia.
  - La sección se dibuja de contorno a contorno: la que acaba dentro del terreno cuenta enteros sus últimos elementos.
  - Si acaba en un contorno por el que pasa agua, tiene que acabar en un nudo. Si no, puede fallar en el agua de parte
    de ese lado.
- **Condiciones nuevas** (punto 3), todas sobre los tipos que ya había:
  - la infiltración vertical, por metro de proyección horizontal: `vertical=True` en `add_segment`, `assign_to_nodes` y
    `assign_side`. No mira hacia dónde da el lado: es para los que ven el cielo;
  - la altura total que varía a lo largo de una línea: `assign_total_head_along`;
  - la presión intersticial impuesta, en kPa: `assign_pore_pressure`.
- **`solve_transient(..., on_step=f)`** (punto 5): llama a `f(etapa, tiempo, resultado)` después de cada paso, con sus
  alturas, sus velocidades y su `kr`. La solución es la misma con ella o sin ella.
- **Cuadriláteros de 4 y 8 nodos** (punto 1): `ogr_core.fem.quads.flow_triangles(puntos)` da los triángulos de un
  elemento de 3, 4, 6 u 8 nodos, sobre sus propios nudos.
  - **No son elementos bilineales ni cuadráticos.** Es lo que ya se hacía con T6: cada nudo tiene su altura y entre
    nudos la altura es lineal. El error baja con el cuadrado del tamaño, también en Q8.

### El modelo y el intercambio

- **Las condiciones por contorno** (punto 6): `ogr_core.fem.bc_geometry`. `conditions_by_boundary(bcs, mesh)` las da
  como líneas y puntos con sus valores, y `apply_conditions(condiciones, malla)` las pone en otra malla y dice las que
  no han encontrado sitio. **El `.ogr` no cambia**: ya lleva la malla y las condiciones, y con las dos basta.
  - El lado entre una cara de rezume y una altura impuesta se da a la cara. Por nudos no es de ninguna, y en una malla
    más fina dejaría un hueco.
- **El lector DXF** (punto 7):
  - `read_dxf(..., ellipses=True)` lee las `ELLIPSE`, con la densidad de puntos de una circunferencia. La que no está en
    el plano del dibujo se deja fuera y se cuenta. Sin la opción se cuentan todas en `skipped`, como antes;
  - `read_dxf(..., keep_arcs=True, curves_as_arcs=True)` da las `SPLINE` y las `ELLIPSE` como arcos que las siguen, a
    menos de 1/6400 de su extensión con la densidad por defecto. Lee las elipses sin pedirlas aparte. Sin la opción,
    una `SPLINE` sigue llegando aplanada;
  - `DxfCatalogue.skipped_by_layer` dice lo que se dejó fuera de cada capa, también de las que no tienen nada legible.
- **`build_regions(..., drawn_vertices=True)`** (punto 7) devuelve los vértices del dibujo al bit, y no los de la
  subdivisión.

### Procesos

- **`ogr_core.api.jobs.freeze_support()`** (punto 9): un programa congelado la llama al empezar, antes de abrir
  ninguna ventana, y ya puede ser el hijo de sus propios trabajos. Llama también a la de `multiprocessing`. Sin
  congelar no hace nada.
- **Una tarea del pool se para sola** (punto 10): `submit_task(pool, f, ...)` y `stop_task(futuro)`. La tarea lo ve donde
  ya veía la parada del pool: `stop_requested()` y `stop_check()`. Caben 4096 sin acabar en cada pool.
- **`workers_for_memory(..., alive=n, unknown=m)`** (punto 10): con `alive`, los procesos ya abiertos no se cuentan en
  contra, y un pool recortado vuelve a crecer cuando hay sitio. `unknown` es el tope cuando no se sabe la memoria libre.
- **`ogr_core.testing.sources`** (punto 13): la lista de carpetas ocultas y la función que recorre los `.py`, para que
  los tests de cada programa las pregunten en vez de copiarlas.

## 2. Lo que tiene que cambiar cada programa (regla 10)

Nada para subir la fijación.

- **OGR FEM2D**, para aprovechar lo que pidió:
  - punto 1: partir sus Q4 y Q8 con `flow_triangles` y dejar de negarles el agua y la advección;
  - punto 2: dar los caudales con `discharge_across`;
  - punto 5: tomar con `on_step` la velocidad de cada paso para la advección del calor;
  - punto 6: `conditions_by_boundary` al abrir un `.ogr`;
  - punto 7: pedir las elipses (`ellipses=True`, o `curves_as_arcs=True` para tenerlas como arcos), y decir en su informe
    lo que llega aplanado; `skipped_by_layer` para decir la capa; `drawn_vertices=True` en vez de su apaño;
  - punto 9: llamar a `freeze_support()` al empezar y retirar el apaño de su punto de entrada y de
    `packaging/launcher.py`. **Hay que probarlo con su instalador**: aquí se ha probado con un proceso que hace de
    programa congelado, no con uno de PyInstaller;
  - punto 13: retirar su lista de carpetas ocultas.
- **OGR Slip2D**: puede usar `freeze_support()`, con la misma prueba, y `ogr_core.testing.sources`. Si ofrece la
  infiltración vertical, su tabla de condiciones tiene que enseñar la marca. Para traer elipses, `ellipses=True`.

## 3. Pruebas

85 casos en nueve archivos: ocho nuevos (73) y `test_project_sources_v023.py` (12), que ahora usa el módulo nuevo.

- **Caudal y factor** (`test_flow_conductivity_factor_v0242.py`, 14):
  - Darcy por capas en serie, el flujo radial de Thiem y la identidad de que un factor es un material de esa
    conductividad;
  - el caudal de una presa rectangular, k(H₁² − H₂²)/2L (Charnyi 1951, en Polubarinova-Kochina 1962). La fórmula no tiene
    zona capilar, y el cálculo se le acerca cuando esa zona se estrecha: +12,4 %, +5,8 % y +2,1 % con el parámetro de
    Gardner a 4, 40 y 400, y 0,7 % con 4000 en una malla más fina. Todas las verticales coinciden con las reacciones a
    10⁻⁶.
- **Condiciones nuevas y pasos** (`test_flow_new_conditions_v0242.py`, 10): el agua de una lluvia es su intensidad por la
  longitud horizontal; una altura lineal en el plano es exacta; la velocidad a mitad de una etapa, contra la difusión en
  un semiespacio (Carslaw y Jaeger 1959, apartado 2.5).
- **Cuadriláteros** (`test_flow_quads_v0242.py`, 7): una altura lineal sale exacta, y el error de la armónica
  x² − y² + xy baja con el cuadrado del tamaño.
- **Condiciones por contorno** (`test_flow_conditions_geometry_v0242.py`, 7): vuelven iguales en su malla, no dejan
  huecos en una más fina y las dos mallas dan el mismo flujo exacto.
- **DXF** (`test_dxf_reader_curves_v0242.py`, 17): la ecuación y el área de la elipse, y una B-spline racional que es una
  circunferencia (Piegl y Tiller 1997), cuyos arcos tienen su centro.
- **Vértices dibujados** (`test_regions_drawn_vertices_v0242.py`, 6), **programa congelado**
  (`test_api_jobs_frozen_v0242.py`, 5) y **tareas del pool** (`test_processes_task_v0242.py`, 7), estas con procesos de
  verdad.
- **Los tests distinguen**: 22 reglas rotas a propósito, una a una; cada una hace fallar al menos un caso.
- **La suite de este repositorio**, sobre `bbb6058` y con `--jobs 6`: 1801 de 1801, sin fugas.
- **La suite entera de OGR Slip2D** (`048a583c`, 0.1.646, que fija la v0.2.41 y aún no estaba en GitHub; copia limpia,
  `--jobs 4 --dev-core`) contra `bbb6058`, en Windows, el 2026-12-31: 8803 casos, 8801 pasan, 0 fallos, 2 saltados, sin
  fugas.
- **La suite entera de OGR FEM2D** (`9e8c02b`, 0.0.194, que fija la v0.2.41; copia limpia, `--jobs 8 --dev-core`)
  contra `bbb6058`, en Windows, el mismo día: 3077 de 3077, sin fugas.
  - Una corrida anterior, contra `bd16490`, dio 5 fallos. Dos eran las elipses (sección 0). Los otros tres pasaron al
    repetirlos solos, uno de ellos a la segunda: es un test de tiempos, y el equipo estaba cargado.
