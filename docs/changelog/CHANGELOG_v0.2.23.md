# OGR Core v0.2.23

**Las reglas del agua, sin proyecto.** `ogr_core.hydraulic.water_rules` tiene las reglas que
deciden la presión intersticial en un punto, qué superficies embalsan y a qué nivel, y si una banda
de suelo pesa saturada. Reciben datos explícitos (polilíneas, números, una `WaterPressureGrid`) y no
importan `ogr_core.project`. Las funciones que leen un proyecto (`pore_pressure_at`,
`ponded_water_level_at`, `ponded_depth_at`, `water_table_y_at`, `Material.gamma_at` y el bucle de
bandas de `_column_weight`) pasan a llamarlas, **con los mismos números, bit a bit**. Es un cambio
compatible.

Lo pidió OGR FEM2D el 2026-12-06, por su spec 010 (D2). Calcula la presión intersticial en cada
punto de integración con los métodos del núcleo y con el mismo significado que en OGR Slip2D, pero
su modelo no es un `Project`.

## 0. Lo que se encontró

- **Las reglas solo se alcanzaban a través de un proyecto de Slip2D.** `pore_pressure_at` mezclaba
  tres cosas: buscar los datos en el proyecto (la superficie asignada al material, la columna de
  suelo, la malla), aplicar las reglas y el campo de elementos finitos. Las reglas se separan
  enteras. Lo que depende del proyecto se queda en él.
- **«La superficie no cubre esa x» se perdía.** `pore_pressure_at` devuelve 0 allí, y el slicer lo
  vuelve a preguntar con `water_surface_defined_at` para negarse a calcular. La regla explícita
  devuelve **None**. `pore_pressure_at` sigue devolviendo 0, como antes.
- **La rejilla fuera de lo que cubre su interpolador da 0, y no es un rechazo.** Se deja así: no
  hay fuente para otra regla.
- **El nivel freático para el peso saturado y el nivel del agua embalsada son dos preguntas** (los
  criterios 2 y 3 de `water_surfaces.py`), aunque hoy las dos se respondan con los niveles
  freáticos. Tienen una función cada una, `water_table_level` y `ponded_water_level`.
- **`pore_pressure` no puede ser un nombre del paquete.** `ogr_core.hydraulic.pore_pressure` es un
  submódulo, y `test_ru_column_v0217` lo importa así. Exportar una función con ese nombre lo
  tapaba. La función se llama `pore_pressure_for`.
- **La Hu automática citaba solo la documentación del programa de referencia.** Ahora cita
  Duncan, Wright y Brandon (2014), *Soil Strength and Slope Stability*, 2.ª ed., ec. 7.15: con
  filtración paralela al talud, u = γw·hw·cos²β. La cita viene de OGR FEM2D y aquí no se ha
  comprobado en el libro; el test comprueba la identidad.

## 1. Qué cambia

`ogr_core/hydraulic/water_rules.py`, exportado también desde `ogr_core.hydraulic`:

- `auto_hu(polyline, x)`: cos² α del tramo sobre x, en [0, 1]. Antes era la privada
  `pore_pressure._auto_hu_at`, que queda como alias.
- `choose_hu(polyline, x, *, own_hu, auto, project_auto, default_hu)`: la Hu automática si la pide
  el material o el proyecto; si no, la del material; si no, la del proyecto. Acotada a [0, 1].
- `grid_governs(grid_value_type, grid, use_grid, method)`: la rejilla manda si el método de agua la
  lee, hay rejilla y el material no la apaga, salvo para u constante y Ru
  (`GRID_EXEMPT_METHODS`).
- `grid_pore_pressure(grid, x, y, gamma_w, value_type, water_table_y)`: u de la rejilla, 0 por
  encima del nivel freático más alto. Una línea piezométrica no recorta.
- `material_pore_pressure(method, x, y, *, gamma_w, surface, own_hu, auto_hu, project_auto_hu,
  default_hu, ru, sigma_v, ponded_depth, constant_u)`: el modelo propio del material.
  - La superficie la elige quien llama.
  - En Ru, u = ru·(σv + γw·d): **σv es la columna de suelo, y la calcula quien llama**.
  - La succión se corta a 0.
  - Devuelve **None si la superficie no cubre x**.
  - `FEM_SEEPAGE` da `ValueError`: ese campo no es un dato de esta función.
- `pore_pressure_for(method, x, y, *, gamma_w, grid, grid_value_type, use_grid, water_table_y,
  **agua_del_material)`: las dos anteriores juntas, en ese orden. Es la que usaría FEM2D.
- `water_table_level(surfaces, x)` y `ponded_water_level(surfaces, x)`, sobre pares
  `(BoundaryType, Polyline)`: el nivel freático más alto sobre x. Las líneas piezométricas y de
  desembalse no cuentan para ninguna de las dos. `PONDING_BOUNDARY_TYPES` se define aquí, y
  `ponded_water` lo reexporta.
- `ponded_depth(level, ground_y)`: el agua por encima del terreno, o 0.
- `band_below_water(water_table_y, y_lo, y_hi)` y `band_unit_weight(γ, γsat, use_sat, y_lo, y_hi,
  water_table_y)`: una banda está bajo el agua si el nivel freático pasa por encima de su punto
  medio. Entonces pesa γsat, si el material lo pide.
- `unit_weight_for(γ, γsat, use_sat, below_water)` vive en `ogr_core/materials/material.py`, que no
  puede importar `hydraulic`, y `water_rules` la reexporta. `Material.gamma_at` la llama.

Lo que sigue en las funciones del proyecto: buscar la superficie asignada al material
(`resolve_water_surface`), la columna de suelo de Ru (`_ru_column_sigma_v`, con su respaldo de un
solo material), el factor de las acciones permanentes (`weight_factor`), el interruptor
`RU_SIGMA_V_FROM_COLUMN`, el campo de elementos finitos y el nivel que prescribe una filtración
(`_fea_level_at`).

`water_surfaces.py` importa `water_table_level` al final del archivo y no al principio, porque
`water_rules` importa `interp_y_on_polyline` de él.

`tests/test_water_rules_v0223.py`: 25 tests.

- **Contra soluciones cerradas** (regla 1):
  - u = γw·h bajo un nivel freático horizontal;
  - u = γw·hw·cos²β con filtración paralela al talud, para β de 10° a 45°;
  - u = ru·γ·z (Bishop y Morgenstern 1960), más γw·d de agua embalsada;
  - una rejilla de altura total sobre un plano: el TPS reproduce el plano, así que u = γw·(H − y).
- **Las reglas**:
  - la precedencia de la rejilla, y que el nivel freático la recorta;
  - el corte de la succión, y la Hu acotada a [0, 1] con su orden de precedencia;
  - None donde la superficie no cubre x, y 0 en `pore_pressure_at` en ese mismo punto;
  - los niveles: solo los freáticos, gana el más alto;
  - el peso de una banda.
- **Regla 7**: cada argumento mueve el número.
- **Las funciones del proyecto llaman a las reglas**: `pore_pressure_at` coincide bit a bit con
  `pore_pressure_for` en un talud con cada modelo, con y sin rejilla, y con los tres tipos de
  valor de la rejilla. Lo mismo para los niveles y `gamma_at`.
- **Sin proyecto**: el código del módulo no importa nada de `project`, y al importarlo en un
  intérprete limpio no se carga ningún `ogr_core.project`.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada. Los números son los mismos, bit a bit (sección 3).
- **OGR FEM2D**: nada obliga. Para usarlo, sube la fijación a `v0.2.23` y llama a
  `pore_pressure_for` (o a sus dos partes) con sus propios datos:
  - la polilínea de la superficie de cada material;
  - σv de la columna de suelo, calculado con sus regiones;
  - la profundidad del agua embalsada (`ponded_water_level` y `ponded_depth`);
  - el nivel freático más alto para el recorte (`water_table_level`).

  Donde la respuesta sea None, la superficie no cubre ese punto, y el programa se niega a calcular.

## 3. Pruebas

**Los mismos bits**, comprobado una vez fuera de la suite, en `main` (`ca0f734`) y en esta rama:
un barrido de 2 048 116 respuestas, todas idénticas (`cmp` de los dos JSON). Barre:

- 193 configuraciones:
  - método de agua (nivel freático o rejilla de altura total, de presión o de presión
    intersticial);
  - Hu automática del proyecto, Hu por defecto, γw;
  - un segundo nivel freático que embalsa sobre la coronación;
  - rejilla TPS, IDW o ninguna;
  - el interruptor de Ru apagado;
- 20 materiales: los seis modelos, con y sin rejilla, con Hu propia, Hu mayor que 1, Hu
  automática, una superficie que no existe, u constante negativa y γsat apagado;
- un talud con dos capas y un nivel freático que no cubre todo el modelo;
- 28 × 18 puntos, dentro y fuera del modelo.

En cada punto se comparan:

- `pore_pressure_at`, sin terreno y con `weight_factor` y `weight_material`;
- `water_surface_defined_at`, `gamma_at`, `ponded_water_level_at`, `ponded_depth_at` y
  `water_table_y_at`;
- `_column_weight` con dos alturas de columna.

| Qué | Resultado |
|---|---|
| `tests/test_water_rules_v0223.py` | 25 de 25 |
| Suite del núcleo entera, `--jobs 4` (Windows), en `bea109e` | 1306 de 1306, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.23 y este changelog | 1306 de 1306, código 0 |

**La velocidad**, medida en este PC con `main` y la rama alternadas, cada una el mejor de 7, sobre
4800 puntos del talud del barrido. Durante la medida corría en la máquina un cálculo del banco de
Slip2D, así que los números absolutos no valen; la comparación entre las dos sí, porque se midieron
alternadas. Tiempos en milisegundos para los 4800 puntos:

| Función | `main` | Rama |
|---|---|---|
| `_column_weight` | 51,7–52,8 | 52,8–54,1 |
| `pore_pressure_at`, nivel freático | 5,1 | 6,2 |
| `pore_pressure_at`, Ru (con su columna) | 63,4–65,5 | 68,6–69,5 |
| `water_table_y_at` | 4,8–4,9 | 5,4 |
| `ponded_water_level_at` | 4,5 | 5,3 |

Son llamadas de función de más: unas décimas de microsegundo por llamada, y un 2 % en la columna,
que es la que domina en el slicer. La duración de la suite de Slip2D no se ha comparado: con la
máquina compartida, su reloj no vale (regla 8).

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR Slip2D `bc56180` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `69192e6` (2026-12-06, terminó a las 16:49) | 7915 casos: 7913 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.23.dev0 … @ 69192e6` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `a238652` (fija `v0.2.22`) **entera**, con `--jobs 8` (su `AGENTS.md`), `--dev-core` y fuera de pantalla, contra `a353e1a` (2026-12-06, terminó a las 17:13). Su sesión dejó el árbol limpio y en pausa | 1365 de 1365, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.23.dev0 … @ a353e1a` y `DEV CORE`. Su árbol estaba limpio antes y después |

`a353e1a` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión, este changelog y `docs/consumidores.md`.
