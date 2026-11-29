# OGR Core v0.2.16

**La tolerancia de Optimize Surfaces tiene una regla en el núcleo (D261 de OGR Slip2D).**
`optimize_tolerance_refusal(search_settings)` rechaza una tolerancia que no sea un número finito
mayor que 0, con un código propio en el catálogo. Es compatible: ningún valor válido cambia y
ninguna regla existente se mueve. OGR Slip2D tiene que poner el castellano del mensaje y su
muestra cuando suba la fijación (sección 2).

Lo pidió OGR Slip2D (2026-11-28), después de su 0.1.527.

## 0. Lo que se encontró

- **El paseo de Monte Carlo de Optimize Surfaces no terminaba.** Se para cuando el factor de una
  pasada se aparta de la media de las cinco últimas menos que `search.optimize_tolerance`
  (`abs(actual - media) < tolerancia`, `ogr_slip2d/optimize.py`, `_converged`). Con 0, un valor
  negativo o NaN eso no se cumple nunca, y si además ningún intento llegaba a evaluarse el paseo no
  acababa. En el talud de ejemplo, con la partida plana (10,25)-(35,15) y el techo cóncavo a 0,
  `timeout 30` lo mataba. Slip2D lo cortó por su lado en su 0.1.527: su motor tiene un corte de
  punto fijo, y su API rechaza ≤ 0 y NaN.
- **Tres puertas, tres respuestas, y ninguna regla en el núcleo.** El diálogo de Slip2D no baja de
  1e-9. Su API rechaza con una cota propia (`ogr_api/settings_schema._BOUNDS`,
  `"search.optimize_tolerance": (0.0, None, "positive")`, estricta). El lector del proyecto, un
  `.ogr` escrito a mano y un guion aceptan el valor sin decir nada. `ogr_core.project.rules` solo
  tenía `optimize_technique_refusal`.
- **+inf tampoco es una tolerancia**, aunque nadie lo había pedido: con ella el criterio se cumple
  siempre, y el paseo se para en cuanto tiene cinco pasadas, encuentren lo que encuentren.
- **NaN obliga a escribir la comprobación al revés.** NaN da falso al compararlo con cualquier
  cosa, así que `v <= 0` lo deja pasar y `not (v > 0)` lo rechaza. La regla usa la segunda forma,
  más `math.isfinite`.
- **Anomalía de la petición**: decía que la suite de Slip2D contra este núcleo saldría en verde
  porque Slip2D aún no pregunta la regla. No es así. Todo código nuevo en
  `ogr_core.project.messages.REFUSALS` hace fallar dos tests de su
  `tests/test_setting_refusals_v1350.py`: `test_the_samples_cover_every_code` (el código no tiene
  muestra) y `test_the_entries_have_the_fields` (su inglés no está en el diccionario de
  castellano). Ya pasó así en la 0.2.14. Con la opción A de la propietaria (2026-11-28), Slip2D
  pone antes el castellano y la muestra, y la regla 8 se corre sobre ese commit suyo.

## 1. Qué cambia

- `ogr_core/project/messages.py`: el código `OPTIMIZE_TOLERANCE_NOT_POSITIVE =
  "rule.optimize_tolerance_not_positive"`, en `REFUSALS`, con la plantilla

  ```
  The Optimize Surfaces tolerance must be a positive number, got {value}.
  ```

- `ogr_core/project/rules.py`: `optimize_tolerance_refusal(search_settings) -> Optional[Refusal]`,
  junto a `optimize_technique_refusal` y con su mismo molde. Lee `optimize_tolerance` y nada más:
  no cambia los ajustes ni importa ningún programa.
  - Devuelve None si el valor, pasado por `float`, es finito y > 0. Pasan el valor por defecto
    (1e-9), 1, un entero y también un número escrito como texto (`"1e-9"`), como lee sus valores
    `seismic_coefficient_refusal`.
  - En los demás casos devuelve `Refusal("optimize_tolerance_not_positive", …)`: 0, −0, los
    negativos, NaN, ±inf y lo que no es un número (`"abc"`, `None`). El mensaje lleva `value`: el
    número tal como se leyó o, si no se pudo leer, el valor que se dio.
  - El docstring explica el porqué: el criterio, NaN, +inf y las tres puertas.
- `docs/consumidores.md`: la fila de OGR Slip2D pasa de `v0.2.14` (su v0.1.505) a `v0.2.15`, que
  fija desde su 0.1.521 (`875d2b0`). La tabla se había quedado atrás.
- `tests/test_optimize_tolerance_rule_v0216.py`: 14 tests.
  - Se rechazan 0, −0, −1, −1e-9, NaN, ±inf, `"abc"`, `None` y una lista.
  - Pasan 1e-9, 1, 5e-324, 0.01, 1e300, el entero 1 y el valor por defecto de `SearchSettings()`.
  - El código es estable. El mensaje lleva el código del catálogo y su valor, y es la plantilla
    rellenada.
  - Los ajustes no cambian.
  - Sobre el proyecto de ejemplo, como lo reproducía la petición.
  - El control: `optimize_technique_refusal` responde igual, y una tolerancia a 0 no le afecta.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**, antes de la regla 8 (opción A) y con la condición de que su suite siga en verde
  contra la `v0.2.15` que fija:
  - el castellano de la plantilla en su diccionario (`ogr_gui/i18n`, junto a «Unknown
    optimisation technique {value!r}…»), con el mismo campo `{value}`. La cadena inglesa exacta:

    ```
    The Optimize Surfaces tolerance must be a positive number, got {value}.
    ```

  - su muestra en `tests/test_setting_refusals_v1350.py` (`_SINCE`), con `'cat': 'core'`, `'code':
    'rule.optimize_tolerance_not_positive'`, `'args': {'value': -1.0}` y `'english': 'The Optimize
    Surfaces tolerance must be a positive number, got -1.0.'`. Contra la `v0.2.15` el código no
    está en `REFUSALS`, así que la muestra tiene que depender de que el núcleo lo tenga.

  Y al subir la fijación a `v0.2.16`:
  - preguntar la regla en `check_analysis_settings` (`ogr_slip2d/analysis_runner.py`, junto a
    `optimize_technique_refusal`);
  - que su API (`ogr_api/settings_schema.py`) consulte la regla para `search.optimize_tolerance` en
    vez de su `_BOUNDS` y su `_STRICT_LOWER`;
  - quitar la condición de la muestra;
  - su fila de `docs/consumidores.md`, aquí.
- **OGR FEM2D**: nada. No lee `REFUSALS` ni tiene Optimize Surfaces.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| `tests/test_optimize_tolerance_rule_v0216.py` | 14 de 14. Contra el núcleo de la `v0.2.15` fallan 13: pasa el control de `optimize_technique_refusal` |
| Suite del núcleo entera, `--jobs 4` (Windows), con el código de `52284de` | 1091 de 1091, sin fugas, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con la versión 0.2.16 | 1091 de 1091, sin fugas, código 0 |
| CI de la PR 62, repetida sobre `2fe9de8` (la fusión de `aff5d14` en `main`), con el `main` de Slip2D en `1d2be8d` | Todo en verde. OGR Slip2D: 7793 casos, 7787 pasan, 0 fallos, 6 saltados |
| CI de la PR 62 (Linux), primera corrida, sobre `dbb28ea` (la fusión de `52284de` en `main`) | Las tres Python del núcleo, las licencias, las fijaciones y OGR FEM2D, en verde. OGR Slip2D, con los dos fallos esperados y ninguno más (7768 casos: 7760 pasan, 2 fallan, 6 saltados): `test_the_entries_have_the_fields` (`rule.optimize_tolerance_not_positive` sin su castellano) y `test_the_samples_cover_every_code`. El mensaje de este último nombra también `rule.block_object_empty`, que no es un fallo: el test compara las muestras quitando los códigos de `RULES`, pero su mensaje imprime la diferencia sin quitarlos, y `block_object_empty` es de `RULES` y aparece como código anidado en una muestra |

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR FEM2D `1e90b74` (fija `v0.2.13`) **entera**, con `--dev-core` y fuera de pantalla, contra `52284de` (2026-11-28 23:56 – 2026-11-29 00:10) | 901 casos: 901 pasan, 0 fallos, ninguna fuga, código 0. `shared: ogr_core 0.2.16.dev0 … @ 52284de`, `DEV CORE` antes y después. Su árbol, limpio antes y después. La corrió esta sesión |
| OGR Slip2D `1d2be8d` (fija `v0.2.15`, con el castellano y la muestra del código nuevo) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `aff5d14` (2026-11-29 00:54–01:01), sin otra suite en marcha | 7793 casos: 7791 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. `shared: ogr_core 0.2.16.dev0 … @ aff5d14`, `DEV CORE` antes y después. Su árbol, limpio antes y después. `test_the_entries_have_the_fields` y `test_the_samples_cover_every_code` pasan. La corrió esta sesión |

`52284de` y `aff5d14` tienen el mismo `ogr_core`: entre ellos solo cambia este changelog. El
commit de la etiqueta cambia además el número de versión.
