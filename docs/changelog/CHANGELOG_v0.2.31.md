# OGR Core v0.2.31

**Dos campos que pidió OGR Slip2D: la grieta de tracción llena hasta una altura medida desde su
propio contorno (`WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY` con
`TensionCrackProperties.height`), y «solo superficies convexas» en el enjambre de partículas
(`SearchSettings.pso_convex_only`).** Más una regla, `tension_crack_height_refusal`. El núcleo
guarda los campos y valida la altura; el nivel en la pared y el filtro de convexidad los aplica el
motor de Slip2D. Es un cambio compatible: ninguna firma cambia, con los dos campos en su valor
por omisión un proyecto se guarda igual que antes, y un archivo de antes se abre igual.

Lo pidió OGR Slip2D el 2026-12-17 (D546 y D495).

## 0. Lo que se encontró

- **Por qué hace falta el modo nuevo.** Los cuatro modos que medían el agua (desde el labio, a una
  cota fija, en porcentaje y con el freático o una piezométrica) no pueden decir «tanta agua sobre
  el fondo de la grieta» cuando el contorno de la grieta está inclinado: la cota fija que da esa
  altura en una pared da otra en la siguiente. El caso 027-4 del banco de Slip2D tiene el contorno
  de (30,785; 26,822) a (60,96; 30,175) m y 6 ft de agua, y hoy queda entre −3,0 y −3,6 % de la
  referencia. Un test de este repositorio usa ese contorno.
- **`crack_bottom_y` ya es el contorno en la x de la pared**: el motor de Slip2D lo interpola en la
  polilínea de la grieta antes de llamar a `water_level_at`. Por eso el modo nuevo es una línea,
  `crack_bottom_y + height`, acotada a `[crack_bottom_y, crack_top_y]` como los demás.
- **Los dos campos se escriben solo cuando no están en su valor por omisión**, como
  `interslice_points` (v0.2.29) y los topes del enjambre (v0.2.30): `height` solo si no es 0 y
  `pso_convex_only` solo si está activado. Si se escribieran siempre, cambiarían el archivo y la
  huella de todos los proyectos guardados antes, sin que nada en ellos hubiera cambiado. Por eso
  `tests/test_pso_minima_caps_v0230.py`, que comprueba que el bloque `search` de un proyecto sin
  topes es el de antes, ahora deja fuera también `pso_convex_only`: ese test no es de validación y
  dice lo mismo que antes.
- **Un archivo con el modo nuevo no se abre en un programa que fije una versión anterior**: el
  valor `filled_height_above_boundary` es desconocido para él y `read_enum` lo rechaza con su
  código (D414). Es lo que debe pasar: si se abriera, calcularía la grieta con otro nivel de agua y
  sin avisar. En cambio, un archivo con `pso_convex_only` sí se abre en un programa viejo, porque
  `SearchSettings.from_dict` ignora las claves que no conoce, y se calcula sin el filtro. Es lo
  mismo que se aceptó para los topes en la v0.2.30.
- **La regla lee la altura sola, sea cual sea el modo**, como las de los topes del enjambre: qué
  puerta la pregunta y cuándo cuenta es cosa del programa. Una altura mayor que la profundidad de
  la grieta es válida: el nivel se acota arriba, como pasa con la profundidad y la cota de los
  otros modos, y como la profundidad cambia con la x de la pared, no hay una altura única con la
  que compararla.
- **Lo mismo que en la 0.2.16, la 0.2.21 y la 0.2.30:** el código nuevo de `REFUSALS`
  (`rule.tension_crack_height_invalid`) hace fallar dos tests de
  `tests/test_setting_refusals_v1350.py` de Slip2D (`test_the_entries_have_the_fields` y
  `test_the_samples_cover_every_code`) hasta que Slip2D pone su castellano y su muestra. **Y el
  miembro nuevo de `WaterLevelMode` hace fallar un tercero**,
  `test_labels_spanish_v1321.py::test_every_member_of_every_enum`, que exige una etiqueta por
  miembro en `L.WATER_LEVEL_MODE` (`ogr_gui/labels.py`). Medido: Slip2D `efe04a3` contra
  `73b887d` da 8116 casos, 8111 pasan, esos 3 fallan y 2 saltados.

## 1. Qué cambia

- `ogr_core/geometry/tension_crack.py`:
  - **`WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY = "filled_height_above_boundary"`**.
  - **`TensionCrackProperties.height: float = 0.0`**, después de `piezo_id`.
  - `water_level_at`: en ese modo, `crack_bottom_y + height`, acotado a
    `[crack_bottom_y, crack_top_y]`.
  - `is_dry`: verdadero en ese modo cuando `height <= 0`.
  - `to_dict` escribe `height` solo si no es 0; `from_dict` lee 0 cuando falta.
- `ogr_core/project/settings.py`:
  - **`SearchSettings.pso_convex_only: bool = False`**, justo después de `pso_max_minima_fos`,
    con los demás `pso_*`.
  - **`ProjectSettings.to_dict`** lo escribe solo si está activado.
- `ogr_core/project/messages.py`: el código `TENSION_CRACK_HEIGHT_INVALID =
  "rule.tension_crack_height_invalid"`, en `REFUSALS`, con la plantilla

  ```
  The height of the water in the tension crack, measured from the crack's boundary, must be a finite number of at least 0, got {value}.
  ```

- `ogr_core/project/rules.py`, junto a las reglas de los topes del enjambre y con su mismo molde:
  **`tension_crack_height_refusal(tension_crack_properties) -> Optional[Refusal]`**. Un número
  finito de al menos 0 pasa, también un entero o un texto que `float` lea. Rechaza los negativos,
  NaN, ±inf, `bool`, `None` y lo que no es un número. La comprobación es `not (v >= 0)` más
  `math.isfinite`, porque NaN da falso con cualquier comparación. No cambia las propiedades.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**, al subir la fijación a `v0.2.31`, en un commit propio:
  - el castellano de `rule.tension_crack_height_invalid` y su muestra en
    `tests/test_setting_refusals_v1350.py`; hasta entonces fallan los dos tests de arriba. Una
    traducción posible: «La altura del agua en la grieta de tracción, medida desde su contorno,
    tiene que ser un número finito de al menos 0; se ha dado {value}.»;
  - la etiqueta del modo nuevo en `L.WATER_LEVEL_MODE` (`ogr_gui/labels.py`); hasta entonces
    falla `test_every_member_of_every_enum`;
  - el modo nuevo en el diálogo y la API, y el test de que mueve el número (regla 7). Según su
    petición, `slicer.py` ya pasa como `crack_bottom_y` el contorno de la grieta en la x de la
    pared, que es lo que el modo necesita;
  - preguntar `tension_crack_height_refusal` en el análisis (`check_analysis_settings`), los
    `_RULES` de su API y el diálogo;
  - el filtro de `pso_convex_only` en su enjambre, con el criterio de convexidad de la búsqueda por
    bloques y del recocido, en el diálogo y la API, y su test de que el ajuste mueve el número
    (regla 7);
  - corregir su fila de `docs/consumidores.md` en este repositorio, o pedir que se corrija (el
    trabajo `pins` de la CI se pone en rojo hasta entonces).
- **OGR FEM2D**: nada. No usa `TensionCrackProperties`, `SearchSettings` ni estas reglas.

## 3. Pruebas

`tests/test_crack_height_pso_convex_v0231.py`, 34 tests:

- el modo y su valor; `height` vale 0 por omisión; los demás modos no leen `height` (ni el nivel
  ni `is_dry`);
- sobre el contorno inclinado del 027-4, el nivel es el contorno más 6 ft en cada x de la pared, y
  sube con la pendiente del contorno; la cota fija que da el mismo nivel en una pared da otro en
  la siguiente; sobre un contorno horizontal, el modo es una cota fija;
- el acotado por arriba y por abajo, la altura 0 y una dentro de la grieta;
- `is_dry` con 0, −0 y negativos, y no con alturas positivas ni en otro modo;
- la ida y vuelta por diccionario y al guardar y abrir un `.ogr`; 0 no se escribe; el bloque de
  un proyecto de antes es el mismo; un bloque o un `.ogr` sin `height` se lee con 0;
- la regla: los valores aceptados y rechazados, su código y su mensaje en `REFUSALS`, que lee la
  altura en todos los modos, que no cambia las propiedades y que el proyecto de ejemplo la pasa;
- `pso_convex_only`: desactivado por omisión, va con los `pso_*`, no se escribe desactivado (los
  otros tres interruptores de convexidad sí, como antes), activado se escribe y vuelve, `to_dict`
  no cambia los ajustes, un bloque sin la clave lo lee desactivado, y vuelve al guardar y abrir.

Mutantes, a mano, contra esos 34 tests:

| Mutante | Fallan |
|---|---|
| `water_level_at` no lee la altura (nivel = fondo) | 5 |
| la altura se mide desde el labio | 7 |
| sin acotar por arriba | 1 |
| sin acotar por abajo | 1 |
| `is_dry` no mira el modo nuevo | 1 |
| `to_dict` escribe siempre `height` | 4 |
| `to_dict` no escribe nunca `height` | 2 |
| `from_dict` no lee `height` | 2 |
| la regla acepta negativos | 3 |
| la regla con `v < 0` en lugar de `not (v >= 0)` (deja pasar NaN) | 2 |
| la regla acepta ±inf | 2 |
| la regla acepta `bool` | 1 |
| `pso_convex_only` se escribe siempre | 1 |
| `pso_convex_only` no se escribe nunca | 2 |
| `pso_convex_only` activado por omisión | 4 |

| Qué | Resultado |
|---|---|
| `tests/test_crack_height_pso_convex_v0231.py` | 34 de 34 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1433 de 1433, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.31 y este changelog | 1433 de 1433, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `73b887d` (regla 8):

| Qué | Resultado |
|---|---|
| OGR Slip2D `efe04a3` (0.1.578, fija `v0.2.30`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (Windows), el 2026-12-17 | 8116 casos: 8111 pasan, **3 fallan**, 2 saltados, ninguna fuga. La cabecera dice `shared: ogr_core 0.2.31.dev0 … @ 73b887d` y `DEV CORE`. Los tres fallos son las etiquetas de Slip2D para lo nuevo (sección 0 y sección 2): `test_labels_spanish_v1321.py::test_every_member_of_every_enum` (falta la etiqueta del modo nuevo en `L.WATER_LEVEL_MODE`) y los dos de `test_setting_refusals_v1350.py`. Su árbol estaba limpio antes y después |
| OGR FEM2D `5a0ac34` (0.0.179, fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla (Windows), el 2026-12-17 | 2968 de 2968, código 0. La cabecera dice `@ 73b887d` y `DEV CORE`. El mismo commit antes y después de la corrida |

| OGR Slip2D `b2ff6e1` (sus etiquetas para lo nuevo, condicionadas a que el núcleo tenga el código y el miembro) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (Windows), contra `c117a32`, el 2026-12-18 | 8116 casos: 8114 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.31.dev0 … @ c117a32` y `DEV CORE`. El mismo commit y el árbol limpio antes y después. Slip2D midió lo mismo con la `v0.2.30` fijada |

Slip2D puso sus etiquetas antes de la etiqueta del núcleo, como en la v0.2.30, y la regla 8 se
corrió sobre ese commit. El diálogo de la grieta todavía no ofrece el modo nuevo: Slip2D lo
cablea al subir la fijación.

`c117a32` tiene el `ogr_core` de esta versión (el de `73b887d`). El commit que lo sigue solo
cambia este changelog y el número de versión.
