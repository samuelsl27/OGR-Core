# OGR Core v0.2.17

**La σv del modelo Ru sale de la columna integrada (D249 de OGR Slip2D).** `pore_pressure_at`
calcula u = ru·σv con σv el peso de la columna de suelo sobre el punto, banda a banda, como pesa la
dovela (`ogr_core.loads.overburden._column_weight`), y no con el γ del material de la base por toda
la profundidad. Es compatible en la API; cambia números en los modelos Ru con capas de distinto γ
encima de la base, o con γsat activado y sin nivel freático que lo justifique (sección 0, A1). El
interruptor de módulo `RU_SIGMA_V_FROM_COLUMN` (encendido) devuelve, apagado, el código de antes
bit a bit.

Lo pidió OGR Slip2D (2026-11-29), después de su 0.1.532, con las decisiones de la propietaria del
mismo día (su `_auditoria/P4_D249/PETICION_OGR_CORE.md`).

## 0. Lo que se encontró

- **La σv de Ru era la del material de la base por toda la profundidad.** La rama
  `RU_COEFFICIENT` de `ogr_core/hydraulic/pore_pressure.py` hacía
  `sigma_v = (weight_material or material).gamma_at(True) * (ground_surface_y - y)`. Con otra capa
  encima, de distinto γ, u sale mal en los dos sentidos. Lo midió Slip2D en su talud de dos capas
  (Ru = 0,3 abajo con γ = 20, 27 bases bajo la otra capa):

  | capa de arriba | σv de antes frente a la columna | Bishop antes | Bishop con la columna |
  |---|---|---|---|
  | γ = 16 | +1,20 % a +23,42 % | 2,243161 | 2,329519 (−3,71 %, del lado seguro) |
  | γ = 24 | −15,95 % a −1,17 % | 2,057654 | 1,995414 (**+3,12 %, del lado inseguro**) |

  `sigma_v_effective_at` (`ogr_core/support/bond.py`) ya integraba σv con `_column_weight` y le
  restaba esta u: comparaba la σv de una columna con la u sacada de otra. Ahora las dos salen de la
  misma.
- **A1 — anomalía de la petición: una capa sin nivel freático no da siempre «igual bit a bit».**
  Antes la rama usaba `gamma_at(True)`: el γsat del material por toda la profundidad cuando el
  material lo activa, **haya o no nivel freático**. `_column_weight` usa γsat solo bajo el nivel
  freático. Con un material Ru con γsat activado y sin nivel freático, σv pasa de γsat·z a γ·z. Es
  igual bit a bit solo si el material no activa γsat (o γsat = γ). La interfaz de Slip2D solo deja
  activar γsat con un nivel freático, pero un archivo antiguo se abre con él activado. La
  propietaria (2026-11-29) aceptó el cambio: sin nivel freático, el γ natural, como pesa la dovela.
  Rompe un test de Slip2D (sección 2).
- **A2 — una columna que no encuentra material pesaba 0.** `_column_weight` busca el material de
  cada banda en las regiones del proyecto. En un proyecto sin materiales, o con materiales y sin
  ninguna región sobre el punto (una llamada directa con un material suelto, como hace un guion o
  un test), no encuentra ninguno y u sale 0 donde antes era ru·γ·z. Con la decisión de la
  propietaria (2026-11-29), ahí la columna es **una sola banda del material que se pasa**, pesada
  con la misma regla: natural encima del nivel freático y saturada debajo.
- **`weight_material` (D230) deja de leerse con el interruptor encendido.** La banda de la base pesa
  con el material de su región, que en una dovela anisótropa generalizada es el propio material
  anisótropo: lo que el argumento llevaba. Solo se lee en el caso A2 y con el interruptor apagado.
- **En el banco de Slip2D no cambia nada.** Su A/B en memoria con 0.1.532 (`ab_d249.py`,
  `ab_d249_0.1.532.json`): los 7 modelos Ru (018, 021, 022, 036, 041, 062 ×2) dan sus 15 factores
  iguales bit a bit. El 022 tiene columnas de dos materiales Ru de γ = 120 los dos: 120·h₁ + 120·h₂
  frente a 120·(h₁ + h₂) salió igual, pero eso es el redondeo, no una garantía.
- **Coste:** cada base Ru hace ahora una búsqueda de regiones (la de `_column_weight`) además de la
  que ya hace el rebanador para el peso de la dovela. No se ha medido.

## 1. Qué cambia

- `ogr_core/hydraulic/pore_pressure.py`:
  - `RU_SIGMA_V_FROM_COLUMN = True`, con su porqué y las fuentes: ru = u/(γ·z) con γ el peso
    específico total (Bishop y Morgenstern 1960; Duncan, Wright y Brandon 2014, ecs. 7.14 y A.12).
  - `_ru_column_sigma_v(project, point, ground_surface_y, fallback)`: la columna de
    `_column_weight(project, x, y, ground_surface_y, 1.0)[0]`, con import diferido de
    `..loads.overburden` (que importa de `hydraulic`), y la banda única del caso A2.
  - En la rama Ru, se conserva todo lo demás: `× weight_factor` sobre el suelo (D226c),
    `+ γw · ponded_depth_at` (v0.1.61), las cargas exteriores fuera y `ground_surface_y is None → 0`.
  - El docstring de `weight_material` dice cuándo se lee; el del módulo, u = Ru·σv.
- `tests/test_ru_column_v0217.py`: 14 tests, cada uno contra una suma escrita a mano.
  - Dos capas horizontales, sin agua, con el nivel freático cortando la de arriba y cortando la de
    abajo: u = ru·Σγᵢhᵢ a 1e-12.
  - Agua embalsada (3 m) y `weight_factor` = 1,35: el factor multiplica el suelo y no el agua.
  - Una capa sin nivel freático y sin γsat: igual bit a bit, encendido y apagado. Con γsat: γ·z
    encendido, γsat·z apagado (A1).
  - Una base anisótropa generalizada enlazada a un material Ru: u con el γ del anisótropo, pase lo
    que pase en `weight_material`; apagado, el argumento vuelve a decidir.
  - A2: proyecto sin materiales (con y sin nivel freático), materiales sin regiones, el terreno
    bajo el punto y `ground_surface_y = None`.
  - Regla 7: apagado, ru·γsat_base·z en las dos capas, distinto del valor encendido.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**, al subir la fijación a `v0.2.17`:
  - `tests/test_material_sat_uw_v160.py::TestRuUsesTheSameSwitch::test_opt_in_uses_saturated_weight`
    espera 0,4·22·10 en `Project("ru")`, sin nivel freático y con γsat activado. Con la columna es
    0,4·18·10 (A1). El test tiene que pedir un nivel freático sobre el punto para que γsat cuente,
    o comprobar los dos lados de la regla.
  - Su suite entera contra este núcleo (sección 3) da 8 fallos, todos por este cambio: con el
    interruptor apagado pasan los 8, y encendido fallan los 8 en un A/B en el mismo proceso. Son de
    dos tipos:
    - **La columna de otra capa (lo que D249 corrige), 2 tests** de `test_base_on_contact_v1462.py`,
      `TestTheCandidateReadsItsOwnMaterial`. La base está en el contacto y toma el material de
      abajo (γ = 21), pero los 20 m de columna que tiene encima son de la capa de arriba (γ = 15).
      - `test_its_ru` espera 0,5·21·20 = 210 y sale 0,5·15·20 = 150.
      - `test_the_water_of_a_generalized_child` espera 0,3·21·20 = 126 (D230: el Ru del hijo por
        el peso del padre) y sale 0,3·15·20 = 90.

      El Ru sigue siendo el del material de la base; lo que cambia es σv. Los valores esperados y
      los docstrings tienen que pasar a la columna.
    - **A1, γsat sin nivel freático, 6 tests:**
      - `test_material_sat_uw_v160.py::TestRuUsesTheSameSwitch::test_opt_in_uses_saturated_weight`
        espera 0,4·22·10 en `Project("ru")`, sin nivel freático y con γsat activado, y sale
        0,4·18·10. Tiene que poner un nivel freático sobre el punto para que γsat cuente, o
        comprobar los dos lados de la regla.
      - Cinco tests de Sarma, todos sobre el círculo de D452: una capa, γ = 18, γsat = 20 activado,
        Ru = 0,7 y sin nivel freático. Su σv pasa de 20·z a 18·z. Son
        `test_sarma_sweep_v1487.py` (`test_the_circle_with_many_wedges`: 75 cuñas, 0,817510 →
        0,818445; `test_where_the_sweep_already_found_it_nothing_moves`: con 60 cuñas el barrido de
        1,05 ya no encuentra la raíz mayor, 0,817059 frente a 0,691725; `test_circle_40`: la raíz
        siguiente, 0,785682 → 0,787930; `test_circle_100_and_problem_5`: el barrido de 100 cuñas,
        0,596451 → 0,798840) y `test_sarma_overflow_v1526.py::TestTheRealCircle::test_its_factor_does_not_move`
        (200 cuñas, 0,821552 → 0,821924).

        Se comprueba que la causa es A1 y no otra: con γsat desactivado, el círculo de 75 cuñas
        da 0,8184448517270251 con el interruptor apagado y encendido, el mismo número. Slip2D
        decide si recaptura los valores o desactiva γsat en el modelo, que no tiene nivel
        freático. La segunda opción conserva lo que esos tests querían medir: las raíces que se
        apiñan, con 60 cuñas sobre las que el barrido acertaba.
  - Lo que su petición ya preveía: el test de Bishop en el talud de dos capas, `d249()` en
    `verificar_cierres.py` y el interruptor en `INTERRUPTORES`.
  - Su fila de `docs/consumidores.md`, aquí.
- **OGR FEM2D**: nada. No llama a `pore_pressure_at` ni tiene el modelo Ru.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| `tests/test_ru_column_v0217.py` | 14 de 14 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el código de `664be81` | 1105 de 1105, sin fugas, código 0 |

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR Slip2D `1f2c059` (fija `v0.2.16`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `664be81` (2026-11-29). En la máquina corría a la vez la suite del núcleo, pero ninguna otra de Slip2D | 7805 casos: 7795 pasan, **8 fallan**, 2 saltados, ninguna fuga. `shared: ogr_core 0.2.17.dev0 … @ 664be81`, `DEV CORE` antes y después. Los 8 son los de la sección 2, y todos se deben a este cambio: en un A/B en el mismo proceso pasan con `RU_SIGMA_V_FROM_COLUMN = False` y fallan con `True`. La corrió esta sesión |
| OGR FEM2D | **No se corrió**, por decisión de la propietaria (2026-11-29): el cambio no toca nada de lo que usa FEM2D, que no llama a `pore_pressure_at` ni tiene el modelo Ru. Una corrida que se había lanzado se paró antes de terminar, y no cuenta |

Entre `664be81` y el commit de la etiqueta, `ogr_core` no cambia: solo cambian este changelog y
el número de versión.
