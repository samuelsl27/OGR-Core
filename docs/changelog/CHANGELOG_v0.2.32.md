# OGR Core v0.2.32

**Cuatro pedidos de OGR Slip2D (su 0.1.583, tanda P11d, 2026-12-18): el nivel freático como dato de
la malla de presiones (D543), un ángulo de usuario para el Corps of Engineers #1 (D544), la forma
del Fellenius con los empujes del agua en las caras y la fuerza de un anclaje en la dovela de su
cabeza (D500), y el id y la línea de empuje del procedimiento generalizado de Janbu (D501).** Más
cuatro reglas con su código. De los cuatro, el núcleo solo aplica D543, en `pore_pressure_at`; los
otros tres los guarda y los valida, y los aplica el motor de Slip2D.

Es un cambio compatible: ninguna firma pierde nada, cada campo nuevo vale lo de antes por omisión
y se escribe solo cuando no tiene ese valor, así que un proyecto sin ellos se guarda byte a byte
como antes y un archivo de antes se abre igual.

## 0. Lo que se encontró

- **El test de D543 no puede usar la tabla 12.2 del manual.** La tabla pone los puntos 16 y 21 de
  la malla del problema 12 en x = 26; el archivo del modelo de la referencia, con el que se calcularon
  sus resultados, los pone en x = 26,5. Con la malla de ese archivo y el freático cada
  ancho/100 (0,40 m), la presión en los puntos medios de las bases del mínimo de Bishop reproduce la
  de la referencia a **0,084 kPa** como máximo (0,038 rms); con la de la tabla, a 0,18 (0,093 rms),
  que no cumple el 0,1 kPa del pedido. El test usa la del archivo y otro test deja escrita la
  diferencia. Para Slip2D: su `construir_modelo.py` del problema 12 usa la tabla del manual y el
  conversor del banco, la del archivo del modelo.
- **Sin el freático, la misma comparación da 24 kPa de error máximo (5,1 rms)**: lo que medía el
  banco de Slip2D (23,9). Justo debajo del freático la malla sola da entre 20 y 28 kPa en el
  problema 12, donde con el freático como dato la presión tiende a 0.
- **La opción está desactivada al construir una malla, no activada como se proponía.** El diálogo y
  la API de Slip2D rehacen la malla con el constructor en cada edición
  (`water_pressure_grid_dialog.py:176`, `ogr_api/ops/groundwater.py:683`), y OGR FEM2D construye
  las suyas igual: con el valor por defecto activado, editar la malla de un archivo de antes la
  habría activado sin decirlo, antes de que Slip2D la cableara, y en FEM2D habría sido un ajuste
  que no hace nada. Decisión de la propietaria (2026-12-18): por defecto desactivada; **Slip2D la
  activa en las mallas que crea su usuario** (diálogo, API, MCP y conversor del banco). Un archivo
  sin la clave la lee desactivada.
- **El límite de 300 puntos cuenta solo los de la malla.** Con los del freático contados, el 010 del
  banco (137 de malla) pasaría a IDW con un freático un poco más largo. Y una malla que se lee por
  IDW (elegido o porque pasa de 300) toma también el freático: el argumento físico (el freático es
  la isobara u = 0) no depende del interpolador, y si no lo tomara la opción no haría nada en esas
  mallas (regla 7).
- **Solo el freático más alto**, el mismo que recorta la malla por encima: un punto de un freático
  más bajo no está donde u = 0. Un punto del freático que coincide con uno de la malla se deja
  fuera (queda el valor de la malla): con los dos, el sistema del spline es singular y la lectura
  caería a IDW sin decirlo.
- **El ajuste depende del freático y el lienzo mueve vértices sin avisar**, así que el muestreo se
  guarda por la geometría de la que sale (los vértices y el ancho) y el ajuste, por el muestreo; no
  por una revisión del proyecto. Coste medido en el problema 12: unos 6 µs más por punto (24 → 30
  µs por llamada a `pore_pressure_at`), la mayor parte por leer un spline de 123 puntos en vez de
  22.
- **La fuerza en la cabeza, solo para `end_anchored`.** El tirante inyectado, el anclaje helicoidal y
  el bulón pasan fuerza al terreno por adherencia entre la cabeza y el corte, así que el argumento
  de la placa no vale para ellos; en esos tipos la opción se rechaza con su código. Va en la
  instancia y no en el tipo, como pedía Slip2D: `EndAnchored.from_dict` hace `cls(**d)`.
- **Un valor desconocido de `ordinary_pore_force` se rechaza al leer el archivo** con
  `file.value_unknown`, como la interpolación de la malla (D429): leído como el de omisión daría
  otro número sin avisar. El ángulo de Corps #1 y la relación de Janbu se leen como estén (sin
  migración por valor, D182) y los rechaza su regla.
- **Siete tests de Slip2D fallan contra este núcleo hasta que Slip2D registra lo nuevo**, como en
  la 0.2.30 y la 0.2.31; ninguno es un número que cambie. Medido: Slip2D `b35fa8a` contra
  `877c077` da 8149 casos, 8140 pasan, 7 fallan y 2 saltados, sin fugas:
  - `test_setting_refusals_v1350.py`: `test_the_entries_have_the_fields` y
    `test_the_samples_cover_every_code`, por los cuatro códigos nuevos (el `rule.block_object_empty`
    que sale en la diferencia es de cómo la imprime el test: la parte izquierda le quita los códigos
    de `rules` y la derecha no);
  - `test_labels_spanish_v1321.py::test_every_member_of_every_enum`: `METHOD_NAMES` no tiene
    `janbu_generalized`;
  - `test_methods_page_v178.py`: `test_every_enum_member_has_a_checkbox` y
    `test_nothing_in_the_enum_is_unimplemented_any_more` (`['janbu_generalized']`): el método está
    en la enumeración y todavía no en el motor ni en la página;
  - `test_api_settings_v1194.py::test_no_string_field_is_left_unclassified`:
    `advanced.ordinary_pore_force` no está en `CHOICES` de `ogr_api/settings_schema.py`;
  - `test_model_hash_mode_v1401.py::test_every_other_advanced_setting_is_in`: el censo da por
    hecho que cada campo de `AdvancedSettings` está en el bloque guardado por omisión y que es
    `bool`, `int` o `float`. Los tres nuevos se escriben solo fuera de su valor por omisión (si se
    escribieran siempre, guardar un proyecto de antes cambiaría su archivo y su huella, y sus
    resultados saldrían caducados sin que nada del modelo hubiera cambiado), y dos no son números
    (`None` y un texto). Lo que el test protege sí se cumple: cambiar cualquiera de los tres cambia
    el bloque y, con él, `model_hash`. Es el test el que tiene que contar con ellos.

## 1. Qué cambia

- `ogr_core/hydraulic/water_pressure_grid.py`:
  - **`WaterPressureGrid.water_table_as_data: bool = False`**, después de `declared_type`.
  - `to_dict` la escribe solo activada; `from_dict` lee `False` sin la clave.
  - `value_at(x, y, zero_points=())` y `pore_pressure_at(..., zero_points=())`: con puntos, la
    lectura con ellos como datos de valor 0; sin puntos, el camino y la caché de antes, sin tocar.
    `pore_pressure_at` los ignora si la malla no los toma.
  - `takes_water_table(value_type)`: activada y de presión de poro o de altura de presión.
  - Constantes `TPS_MAX_POINTS = 300`, `WATER_TABLE_AS_DATA_TYPES`,
    `WATER_TABLE_SAMPLES_PER_WIDTH = 100`.
- `ogr_core/hydraulic/water_rules.py`: **`water_table_zero_points(surfaces, width)`**, el muestreo
  (vértices y un punto cada `width/100`, cada tramo en partes iguales, solo el freático más alto,
  sin repetidos); `grid_pore_pressure(..., zero_points=())` y
  `pore_pressure_for(..., grid_zero_points=())`, opcionales.
- `ogr_core/hydraulic/water_surfaces.py`: **`grid_zero_points_at(project)`**, con el ancho del
  contorno externo (sin contorno, el de los freáticos). `ogr_core.hydraulic` exporta las dos.
- `ogr_core/hydraulic/pore_pressure.py`: `pore_pressure_at` pasa los puntos a la malla cuando la
  malla los toma.
- `ogr_core/testing/leaks.py`: la caché del muestreo (`water_surfaces._zero_points`,
  `lru_cache(maxsize=32)`) en la lista blanca de la suite.
- `ogr_core/project/settings.py`:
  - **`LEMMethod.JANBU_GENERALIZED = "janbu_generalized"`**.
  - **`AdvancedSettings.corps1_interslice_angle_deg: Optional[float] = None`**,
    **`ordinary_pore_force: str = "turnbull_hvorslev"`** y
    **`janbu_gps_thrust_ratio: float = 1/3`**, después de `zero_strength_in_tension`.
  - Constantes `ORDINARY_PORE_FORCES = ("turnbull_hvorslev", "side_water_thrusts")` y
    `JANBU_GPS_THRUST_RATIO_DEFAULT`.
  - `AdvancedSettings.from_dict` rechaza un `ordinary_pore_force` desconocido;
    `ProjectSettings.to_dict` escribe los tres solo fuera de su valor por omisión.
- `ogr_core/support/support.py`: **`SupportType.FORCE_AT_HEAD`** (`True` solo en `EndAnchored`);
  **`SupportInstance.force_at_head: bool = False`** y lo mismo en `SupportPattern`, que lo pasa a
  los soportes que genera; los dos lo escriben solo activado.
- `ogr_core/project/messages.py`, en `REFUSALS`:
  - `rule.corps1_interslice_angle_invalid`: «The interslice force angle of Corps of Engineers #1
    must be a finite number of degrees above -90 and below 90, or none to use the chord of the
    surface, got {value}.»
  - `rule.ordinary_pore_force_unknown`: «Unknown form of the pore-water force of the Ordinary method
    {value!r}: it has to be one of {allowed}.»
  - `rule.support_force_at_head_invalid`: «The force of support {name!r} can be applied in the slice
    of its head only for an end-anchored support, with true or false; the support is {type_id!r}
    and got {value}.»
  - `rule.janbu_gps_thrust_ratio_invalid`: «The line of thrust of Janbu's generalized procedure
    must be a finite fraction of the height of the side above 0 and below 1, got {value}.»
- `ogr_core/project/rules.py`: **`corps1_interslice_angle_refusal(advanced)`** (None, o finito en
  (−90, 90)), **`ordinary_pore_force_refusal(advanced)`**,
  **`janbu_gps_thrust_ratio_refusal(advanced)`** (finito en (0, 1)) y
  **`support_force_at_head_refusal(support)`**. Todas rechazan `bool` donde va un número, y NaN.
- `ogr_core/report/report_generator.py`: «Janbu Generalized» en los nombres de los métodos.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**, al subir la fijación a `v0.2.32`, en un commit propio:
  - el castellano de los cuatro códigos nuevos y sus muestras en
    `tests/test_setting_refusals_v1350.py` (hasta entonces fallan sus dos tests de la sección 0);
  - `janbu_generalized` en `METHOD_NAMES` (`ogr_gui/labels.py`), en la página de métodos y en el
    motor (hasta entonces fallan `test_every_member_of_every_enum` y los dos de
    `test_methods_page_v178.py`);
  - `advanced.ordinary_pore_force` en `CHOICES` de `ogr_api/settings_schema.py`, con
    `ORDINARY_PORE_FORCES` (hasta entonces falla `test_no_string_field_is_left_unclassified`);
  - el censo de `tests/test_model_hash_mode_v1401.py`: los tres campos nuevos no se guardan en su
    valor por omisión, y el ángulo (`None` o un número) y la forma del Fellenius (un texto) no son
    del tipo que sabe cambiar; que compruebe que un valor distinto del de omisión se guarda y cambia
    `model_hash` (hasta entonces falla `test_every_other_advanced_setting_is_in`);
  - **D543**: activar `water_table_as_data` en las mallas que crea su usuario (diálogo, API, MCP y
    conversor del banco), conservando el valor de la malla que se edita; ofrecerla en el diálogo y
    la API, desactivada o atenuada con una malla de alturas totales, donde no hace nada. El motor
    no cambia: `pore_pressure_at` ya la aplica. Si el lienzo dibuja la malla con `value_at` sin el
    freático, dibuja otra presión que la del análisis: pasarle `grid_zero_points_at(project)`;
  - **D544**: leer `corps1_interslice_angle_deg` en `CorpsOfEngineers1._theta_angles` (reflejado
    con el sentido, como la cuerda), en el diálogo y la API, con su test (apéndice G del EM
    1110-2-1902, F = 1,35 con θ = 19,4°);
  - **D500**: leer `ordinary_pore_force` en `build_method` y `force_at_head` en
    `compute_support_effects` (la dovela por `head.x`), en el diálogo, la API y el MCP, con sus
    tests (VM03: 1,424 y 1,534 ± 0,3 %; la identidad con un freático horizontal);
  - **D501**: el método, con `janbu_gps_thrust_ratio`, y su test (Cheng y Lau 2014, tabla 2.6,
    1,024);
  - preguntar las cuatro reglas en el análisis (`check_analysis_settings`), los `_RULES` de su API y
    los diálogos;
  - corregir su fila de `docs/consumidores.md` en este repositorio, o pedir que se corrija.
- **OGR FEM2D**: nada obligatorio. Su `_grid` construye la malla sin la opción, así que no cambia
  ningún número. Si un día la quiere, pasa `grid_zero_points=water_table_zero_points(surfaces,
  ancho)` a `pore_pressure_for`.

## 3. Pruebas

`tests/test_grid_water_table_v0232.py`, 28 tests:

- **el problema 12 contra el archivo de resultados de la referencia** (regla 1): con el freático como dato, la
  presión de las 30 dovelas del mínimo de Bishop a menos de 0,1 kPa (0,084) y 0,05 rms; sin él, más
  de 20 kPa (23,96) y 4 rms; lo mismo por `pore_pressure_at` del proyecto que por la regla
  explícita, bit a bit; con la tabla 12.2 del manual, más de 0,15 kPa;
- la opción: desactivada por omisión; mueve la presión (regla 7: 8,8 frente a 27,9 kPa a 0,2 m
  bajo el freático, donde la hidrostática da 1,96); desactivada, ignora los puntos; una malla de
  alturas totales no los toma; una de alturas de presión, sí, con la misma presión que la de
  presión de poro; continuidad al cruzar el freático; sin freático no cambia nada; un freático
  movido en su sitio cambia el ajuste;
- el muestreo: 101 puntos en el 12, cada 0,4 m, con los vértices; cada tramo en partes iguales;
  solo el freático más alto; un punto compartido una vez; las líneas piezométricas no cuentan; sin
  ancho válido, ninguno; el ancho del proyecto es el del contorno externo;
- el ajuste: un punto de la malla sobre el freático conserva su valor y el spline sigue siendo el
  spline; el límite de 300 cuenta solo los puntos propios; IDW también los toma; sin puntos, el
  ajuste y la caché de antes; la malla viaja por pickle y `deepcopy`;
- el archivo: solo se escribe activada, sin la clave se lee desactivada, ida y vuelta, y por el
  `.ogr`.

`tests/test_p11d_settings_v0232.py`, 24 tests: los valores por omisión, el método y su nombre en el
informe (cada miembro de `LEMMethod` tiene el suyo), el orden de los campos; el bloque por omisión es
el de antes, cada campo solo y los tres juntos van y vuelven, un bloque sin las claves lee los
valores por omisión, un `ordinary_pore_force` desconocido se rechaza al leer con
`file.value_unknown`, el ángulo y la relación se leen como estén; las cuatro reglas con sus valores
aceptados y rechazados (NaN, ±inf, `bool`, textos), su código y su mensaje en `REFUSALS`; la fuerza
en la cabeza: desactivada, solo `end_anchored` la declara, no es campo del tipo, se escribe solo
activada, va y vuelve, el patrón la pasa, y la regla la rechaza en los demás tipos y con valores que
no son `bool`.

Mutantes, a mano, contra esos 52 tests:

| Mutante | Fallan |
|---|---|
| el límite de 300 cuenta también el freático | 1 |
| la malla de alturas totales también toma el freático | 1 |
| no se descartan los puntos del freático que coinciden con la malla | 1 |
| todos los freáticos, no solo el más alto | 1 |
| un punto cada ancho/20 | 6 |
| un archivo sin la clave la lee activada | 2 |
| `to_dict` escribe siempre `water_table_as_data` | 2 |
| `pore_pressure_at` no pasa el freático | 2 |
| el ángulo de Corps #1 se escribe siempre | 2 |
| la regla del ángulo acepta ±90 | 1 |
| la regla de Janbu con `v <= 0 or v >= 1` (deja pasar NaN) | 1 |
| el patrón no pasa `force_at_head` a sus soportes | 1 |
| `EndAnchored` no declara `FORCE_AT_HEAD` | 2 |

| Qué | Resultado |
|---|---|
| Los dos archivos nuevos | 52 de 52 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1485 de 1485 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.32 y este changelog | 1485 de 1485, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `877c077` (regla 8):

| Qué | Resultado |
|---|---|
| OGR Slip2D `b35fa8a` (0.1.583, fija `v0.2.31`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (Windows), el 2026-12-18 | 8149 casos: 8140 pasan, **7 fallan**, 2 saltados, ninguna fuga. La cabecera dice `shared: ogr_core 0.2.32.dev0 … @ 877c077` y `DEV CORE`. Los siete son los de la sección 0: Slip2D todavía no registra lo nuevo. Su árbol estaba limpio antes y después |
| OGR FEM2D `5a0ac34` (0.0.179, fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla (Windows), el 2026-12-18 | 2968 casos: 2967 pasan, 1 falla. La cabecera dice `@ 877c077` y `DEV CORE`. El fallo es un cronómetro de su interfaz, `test_gui_interpret_v0015.py::test_case_005` (primer dibujo 1,25 s, tope 1,0 s, con ocho procesos en la máquina), que no pasa por nada de este cambio; ese archivo solo, contra el mismo núcleo: 19 de 19 (0,65 a 0,88 s). El mismo commit y el árbol limpio antes y después |

| OGR Slip2D `b61412c` (sus registros de lo nuevo, condicionados a que el núcleo lo tenga) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (Windows), contra `9032948`, el 2026-12-18 | 8150 casos: 8148 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.32.dev0 … @ 9032948` y `DEV CORE`. El mismo commit y el árbol limpio antes y después. Slip2D midió lo mismo con la `v0.2.31` fijada |

Slip2D registró lo nuevo antes de la etiqueta del núcleo, como en la v0.2.30 y la v0.2.31, y la
regla 8 se corrió sobre ese commit. En ese commit Slip2D encontró un octavo test,
`test_the_method_names_are_the_engines`, que solo fallaba al arreglar los otros siete; ahora compara
con el motor los métodos que el motor ya tiene. `janbu_generalized` sale en su página de métodos
atenuado, como «todavía no implementado», hasta que lo tenga el motor (regla 7). Slip2D cablea los
cuatro campos al subir la fijación.

`9032948` tiene el `ogr_core` de esta versión (el de `877c077`). El commit que lo sigue solo
cambia este changelog y el número de versión.
