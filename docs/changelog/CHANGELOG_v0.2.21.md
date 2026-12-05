# OGR Core v0.2.21

**El extremo inferior del rango de λ tiene una regla en el núcleo (D473 de OGR Slip2D).**
`MIN_LAMBDA_FLOOR = -1.5` es el suelo de la rejilla calibrada de λ de Spencer y GLE, y
`lambda_range_refusal(advanced)` rechaza un `min_lambda` por debajo de él o que no sea un número
finito, con un código propio en el catálogo. Es compatible: ningún valor que hoy cambie el número
se rechaza, y no hay migración. OGR Slip2D ya tiene el castellano del mensaje y su muestra (su
`b7bf483`); al subir la fijación cablea sus puertas (sección 2).

Lo pidió OGR Slip2D el 2026-12-05, con su 0.1.542
(`Slip2D\referencias\_traspaso_ogr_core_0.2.21\PEDIDO_lambda_range_refusal.md`). La propietaria
decidió ese día rechazar el valor y no migrarlo.

## 0. Lo que se encontró

- **Un `min_lambda` por debajo de −1,5 no hace nada** (regla 7). Lo midió Slip2D con su 0.1.541 y
  el núcleo 0.2.19. `LEMMethod.lambda_grid` recorta su rejilla calibrada `_LAMBDA_SHAPE` (de −1,5
  a 1,5) con `[min_lambda, max_lambda]` **y** con el alcance de la propia forma. Si la forma no
  encuentra horquilla, la extensión que se muestrea solo sube (v0.1.90). Por eso −3 da exactamente
  lo mismo que −1,5. Ningún `.ogr` de su banco (33 204) ni de su suite pide menos de −1,5, y las
  únicas raíces por debajo que aparecen son de GLE, de la familia espuria de su D143.
- **La plantilla inglesa que proponía el pedido escribía mal el valor que rechaza.** `{value:g}`
  da seis cifras significativas, así que −1,5000001 salía como «-1.5»: la frase rechazaba el mismo
  suelo que pedía. Además, «is below» es falso para NaN y +inf, que la regla también rechaza. La
  plantilla usa `{value}` y dice qué hace falta (un número finito de al menos el suelo). La
  propietaria la aceptó antes de que Slip2D pusiera su castellano.
- **El mensaje va en `REFUSALS` y no en `RULES`.** El pedido nombraba `RULES`, pero el molde que
  pedía, `optimize_tolerance_refusal`, tiene el suyo en `REFUSALS`, que es la tabla de lo que
  rechazan los ajustes.
- **Lo mismo que en la 0.2.16:** todo código nuevo en `REFUSALS` hace fallar dos tests de
  `tests/test_setting_refusals_v1350.py` de Slip2D hasta que Slip2D pone su castellano y su
  muestra. Medido: Slip2D `b9c4238` contra `e99ad82` daba 7877 casos, 7873 pasan y 2 fallan
  (`test_the_entries_have_the_fields` y `test_the_samples_cover_every_code`), ninguno más. Con la
  opción A de la propietaria, Slip2D los puso primero (`b7bf483`) y la regla 8 se corrió sobre ese
  commit.

## 1. Qué cambia

- `ogr_core/project/settings.py`: la constante `MIN_LAMBDA_FLOOR = -1.5`, encima de
  `AdvancedSettings`. El comentario de `min_lambda` remite a ella. Slip2D comprobará con un test
  que `min(_LAMBDA_SHAPE)` es esta constante: el motor la lee de aquí y no define otra.
  `AdvancedSettings.from_dict` no cambia. Un −3 se lee como −3, y lo rechaza el análisis con el
  mensaje (D182: una migración por valor se come una elección deliberada). Las migraciones por
  presencia de la 0.2.18 siguen igual.
- `ogr_core/project/messages.py`: el código `MIN_LAMBDA_BELOW_FLOOR =
  "rule.min_lambda_below_floor"`, en `REFUSALS`, con la plantilla

  ```
  The minimum λ must be a finite number of at least {floor:g}, the lowest λ the interslice-force search of Spencer and GLE can reach (a lower value would change nothing); got {value}.
  ```

- `ogr_core/project/rules.py`: `lambda_range_refusal(advanced) -> Optional[Refusal]`, junto a
  `optimize_tolerance_refusal` y con su mismo molde. Solo lee `min_lambda` y no cambia los
  ajustes.
  - Devuelve None si el valor, pasado por `float`, es finito y ≥ −1,5. Pasan el suelo, el valor
    por defecto (−0,1), 0, 1, un entero y un número escrito como texto.
  - En los demás casos devuelve `Refusal("min_lambda_below_floor", …)`: −3, −1,5000001, el
    flotante anterior a −1,5, NaN, ±inf y lo que no es un número. La comprobación es
    `not (v >= floor)` más `math.isfinite`, porque NaN da falso con cualquier comparación. El
    mensaje lleva `value`, el número tal como se leyó o, si no se pudo leer, el valor que se dio, y
    `floor`.
  - No mira `max_lambda`: por arriba sí hay extensión, y ese ajuste mueve el número.
- `tests/test_lambda_range_rule_v0221.py`: 23 tests.
  - El suelo es −1,5 y el valor por defecto está por encima.
  - Se rechaza lo de la lista anterior, con el código. Lo que pasa, pasa con cualquier
    `max_lambda`, incluidos NaN y ±inf.
  - Los ajustes no cambian. Se comprueba también sobre el proyecto de ejemplo.
  - El mensaje lleva su código, su valor y el suelo, y −1,5000001 sale con sus cifras.
  - `from_dict` conserva −3, también en un bloque completo de hoy, y el análisis rechaza lo
    leído. Como control, las migraciones por presencia y `optimize_tolerance_refusal` responden
    como antes.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: el castellano y la muestra ya están (`b7bf483`). La muestra solo cuenta si el
  núcleo tiene el código. Al subir la fijación a `v0.2.21` (su 0.1.543):
  - preguntar `lambda_range_refusal` en sus puertas: `check_analysis_settings`, los `_RULES` de su
    API y el diálogo;
  - comprobar en un test que `min(_LAMBDA_SHAPE) == MIN_LAMBDA_FLOOR`;
  - quitar la condición de la muestra;
  - su fila de `docs/consumidores.md`, aquí.
- **OGR FEM2D**: nada. No lee `REFUSALS` ni tiene Spencer ni GLE.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| `tests/test_lambda_range_rule_v0221.py` | 23 de 23 |
| Suite del núcleo entera, `--jobs 4` (Windows), en `e99ad82` | 1261 de 1261, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.21 y este changelog | 1261 de 1261, código 0 |

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR Slip2D `b7bf483` (fija `v0.2.19`, con el castellano y la muestra del código nuevo) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `e99ad82` (2026-12-05, terminó a las 18:46) | 7877 casos: 7875 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.21.dev0 … @ e99ad82` y `DEV CORE`. Su árbol estaba limpio antes y después. La corrió esta sesión |
| OGR Slip2D `b9c4238` (antes del castellano), igual | 7877 casos: 7873 pasan, 2 fallan (los dos de la sección 0), 2 saltados |
| OGR FEM2D | **No se corrió en Windows, por decisión de la propietaria** (2026-12-05). El cambio solo añade una regla y un mensaje que FEM2D no lee, y FEM2D fija `v0.2.20`. Además, su árbol tenía trabajo sin commit de su spec 009, y la copia limpia de su HEAD (`ac49721`) necesitaba su motor compilado, que no está en git. La CI de la PR 79 corre su suite contra este núcleo en Linux |

`e99ad82` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo añaden este
changelog y cambian el número de versión.
