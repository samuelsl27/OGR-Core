# OGR Core v0.2.30

**Los dos topes del enjambre de partículas multimodal: `SearchSettings.pso_max_minima` y
`pso_max_minima_fos`.** Son dos campos nuevos, con `None` por defecto (sin tope), y dos reglas que
dicen qué valor es válido. Solo cuentan con `pso_multiple_minima` activado. El núcleo los guarda y
los valida; el enjambre que los aplica es el del motor de Slip2D. Es un cambio compatible: ninguna
firma cambia, un proyecto sin topes se guarda igual que antes y un archivo de antes se abre igual.

Lo pidió OGR Slip2D el 2026-12-16 (D495).

## 0. Lo que se encontró

- **A diferencia de `interslice_points` (v0.2.29), un archivo con topes sí se abre en un programa
  que fije una versión anterior.** `SearchSettings.from_dict` descarta las claves que no conoce
  desde la v0.1.103, así que un programa viejo abre el archivo y lo calcula sin tope, sin avisar.
  Se acepta así: el tope solo recorta la lista de mínimos que se informa, y no cambia ninguno de
  ellos. El comentario junto a los campos lo dice.
- **Lo mismo que en la 0.2.16 y la 0.2.21:** los dos códigos nuevos de `REFUSALS` hacen fallar dos
  tests de `tests/test_setting_refusals_v1350.py` de Slip2D (`test_the_entries_have_the_fields` y
  `test_the_samples_cover_every_code`) hasta que Slip2D pone su castellano y sus muestras. Medido:
  Slip2D `4798bb5` contra `4a5c9d8` daba 8080 casos, 8076 pasan, 2 fallan (esos dos) y 2 saltados.
  Slip2D los puso primero (`4ea9913`), con las muestras condicionadas a que el núcleo tenga el
  código, y la regla 8 se corrió sobre sus commits siguientes.
- **En la CI (Linux), un test de Slip2D sobre el problema 109 fallaba contra este núcleo y pasaba
  contra `main`, con el mismo Slip2D.** Era
  `test_surface_altering_respread_v1573.py`, con `4798bb5` y con `4ea9913`. En Windows los dos
  núcleos daban el mismo factor, cifra a cifra, con cualquier `PYTHONHASHSEED` de 0 a 3. El cambio
  de este núcleo no toca la búsqueda. Slip2D lo investigó (regla 6): Surface Altering es caótico
  en ese problema, y un cambio de 1e-12 m en el punto de partida cambia el mínimo que encuentra;
  en Linux el redondeo de la máquina basta. Su evidencia está en su
  `_auditoria/P11c/d540_sensibilidad_109.*` y `d540_conjunto_109.*`. Lo arregló en su `e1aea3a`:
  el test toma la mediana de 7 arranques con un margen del 3 % (antes, un arranque con el 1 %), y
  un test espía comprueba que el interruptor actúa donde dice (regla 7). Afloja un test suyo de
  validación; la decisión es de Slip2D.
- **El trabajo de FEM2D de la CI falló por dos tests suyos, ninguno de este cambio.** FEM2D no usa
  `SearchSettings` ni las reglas de este archivo.
  - `test_gui_solver_v0017.py::test_it_does_not_stand_still_with_thousands_of_iterations`
    (límite 0,25 s) falló en tres corridas contra este núcleo (0,61 s, 0,37 s y 0,44 s, con FEM2D
    `e6bca7c`, `13ecde3` y `5c8bf9d`) y en una contra `main` (0,50 s, `8d7f355`), siempre en la
    primera lectura. La causa era suya: cada ventana del modelo instalaba su propio filtro de
    eventos en la aplicación, y con cientos de ventanas vivas cada evento pasaba por cientos de
    llamadas a Python. Lo arregló en su v0.0.174 (`eabb0a9`) con un solo filtro.
  - `test_joint_water_v0170.py::TestNotInstalled::test_in_a_consolidation_it_is_the_mesh_without_it`,
    un test nuevo de su v0.0.170, falló contra este núcleo con FEM2D `eabb0a9` y pasó contra `main`
    con el mismo commit. Comparaba los desplazamientos de dos mallas que no son el mismo sistema
    (166 nudos contra 121) con `atol=1e-12`. En este PC, con los dos núcleos, la diferencia sale
    idéntica, cifra a cifra: 8,895e-13 en el primer paso, dentro del límite por un 11 %. En Linux
    cae dentro o fuera según la máquina que toque. Lo arregló en su v0.0.175 (`1b03cd2`) con una
    tolerancia relativa, como su hermano del dinámico; el motor no cambia.
  - La primera corrida (`e6bca7c`) tuvo además dos fallos del tutorial `01-tunel-circular`, que
    pasaban en local con este núcleo y no volvieron con `13ecde3`.

## 1. Qué cambia

- `ogr_core/project/settings.py`:
  - **`SearchSettings.pso_max_minima: Optional[int] = None`**: si no es `None`, el enjambre
    informa como mucho de ese número de mínimos, los de menor factor de seguridad.
  - **`SearchSettings.pso_max_minima_fos: Optional[float] = None`**: si no es `None`, solo de los
    mínimos con factor menor que ese valor.
  - Los dos van justo después de `pso_niche_radius_pct`. `from_dict` no cambia: lee el valor tal
    cual, y rechazar uno malo es cosa de las reglas.
  - **`ProjectSettings.to_dict`** escribe cada clave solo si no es `None`, como `interslice_points`
    (v0.2.29). Así ni el archivo ni la huella de un proyecto sin topes cambian, tampoco con el
    enjambre multimodal activado.
- `ogr_core/project/messages.py`: los códigos `PSO_MAX_MINIMA_INVALID =
  "rule.pso_max_minima_invalid"` y `PSO_MAX_MINIMA_FOS_INVALID =
  "rule.pso_max_minima_fos_invalid"`, en `REFUSALS`, con las plantillas

  ```
  The maximum number of minima the Particle Swarm reports must be a whole number of at least 1, got {value}.
  The factor of safety below which the Particle Swarm reports a minimum must be a finite number above 0, got {value}.
  ```

- `ogr_core/project/rules.py`, junto a `optimize_tolerance_refusal` y con su mismo molde. Las dos
  leen el valor solo, esté o no activado `pso_multiple_minima`, y no cambian los ajustes:
  - **`pso_max_minima_refusal(search) -> Optional[Refusal]`**: `None` pasa; un entero de al menos
    1 pasa. Rechaza 0, los negativos, los reales (también 3.0), `bool` y el texto.
  - **`pso_max_minima_fos_refusal(search) -> Optional[Refusal]`**: `None` pasa; un número finito
    mayor que 0 pasa, también un entero o un texto que `float` lea. Rechaza 0, los negativos, NaN,
    ±inf (+inf como tope no recorta nada, que es lo que dice `None`), `bool` y lo que no es un
    número. La comprobación es `not (v > 0)` más `math.isfinite`, porque NaN da falso con
    cualquier comparación.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: el castellano y las muestras ya están (`4ea9913`). Las muestras solo cuentan si
  el núcleo tiene el código. Al subir la fijación a `v0.2.30`, en un commit propio:
  - preguntar `pso_max_minima_refusal` y `pso_max_minima_fos_refusal` en sus puertas:
    `check_analysis_settings`, los `_RULES` de su API y el diálogo;
  - quitar la condición de las dos muestras de `tests/test_setting_refusals_v1350.py`;
  - aplicar los topes en su enjambre multimodal. El test de la regla 7, el que demuestra que cada
    tope cambia la lista de mínimos, es suyo: el núcleo solo los guarda y los valida;
  - corregir su fila de `docs/consumidores.md` en este repositorio, o pedir que se corrija (el
    trabajo `pins` de la CI se pone en rojo hasta entonces).
- **OGR FEM2D**: nada. No usa `SearchSettings` ni estas reglas.

## 3. Pruebas

`tests/test_pso_minima_caps_v0230.py`, 22 tests:

- los dos valores por defecto son `None` y los campos van detrás de `pso_niche_radius_pct`;
- sin topes, las claves no están en `to_dict` ni en el archivo, tampoco con el enjambre
  multimodal activado; con uno solo puesto, solo se escribe ese; `to_dict` no cambia los ajustes;
- los topes vuelven idénticos por `ProjectSettings` y al guardar y abrir un `.ogr`;
  `SearchSettings.from_dict` ignora una clave desconocida;
- los valores aceptados y rechazados de cada regla, con su código y su mensaje en `REFUSALS`;
- el proyecto de ejemplo pasa las dos reglas, y un tope malo no hace saltar
  `optimize_tolerance_refusal`.

Mutantes, a mano, contra esos 22 tests:

| Mutante | Resultado |
|---|---|
| `to_dict` escribe siempre las dos claves | 3 fallan |
| `pso_max_minima` acepta `bool` | 1 falla |
| `pso_max_minima` acepta 0 | 3 fallan |
| `pso_max_minima` acepta cualquier real | 1 falla |
| `pso_max_minima_fos` acepta ±inf | 2 fallan |
| `pso_max_minima_fos` con `v <= 0` en lugar de `not (v > 0)` (deja pasar NaN) | 2 fallan |
| `pso_max_minima_fos` acepta 0 | 1 falla |
| `pso_max_minima_fos` acepta `bool` | 1 falla |

| Qué | Resultado |
|---|---|
| `tests/test_pso_minima_caps_v0230.py` | 22 de 22 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1399 de 1399, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.30 y este changelog | 1399 de 1399, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `4a5c9d8` (regla 8):

| Qué | Resultado |
|---|---|
| OGR Slip2D `e1aea3a` **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (Windows), el 2026-12-16 | 8081 casos: 8079 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.30.dev0 … @ 4a5c9d8` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR Slip2D `e1aea3a` en la CI de la PR 105 (Linux, Python 3.11), contra `c300ec2` (la fusión de `4a5c9d8` con `main`) | 8081 casos: 8075 pasan, 0 fallos, 6 saltados |
| OGR FEM2D `1b03cd2` (0.0.175, fija `v0.2.26`) en la CI de la PR 105 (Linux, Python 3.11), contra `c300ec2`, el 2026-12-17 | 2968 casos: 2968 pasan, 0 fallos |

**FEM2D no se corrió entero en este PC.** La corrida contra `4a5c9d8` no valió: el árbol de FEM2D
pasó de `e6bca7c` a `e07b8ef` a mitad de corrida (otra sesión), con cambios del motor sin commit,
y un trozo murió por falta de memoria del motor Rust (`0xC0000409`). La propietaria dio por buena,
para la regla 8, la corrida de la CI en Linux, como en la 0.2.21.

`4a5c9d8` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian este
changelog y el número de versión.
