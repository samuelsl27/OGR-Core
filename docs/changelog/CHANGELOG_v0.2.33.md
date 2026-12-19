# OGR Core v0.2.33

**El docstring de `composite_strength` dice lo que hace la función y cita sus dos usos por su
fuente.** Lo pidió OGR Slip2D después de sus 0.1.588 y 0.1.589 (ficha D544 de su banco). Solo cambia
documentación: ningún número, ninguna firma, ningún test. Es un cambio compatible.

## 0. Lo que se encontró

- **El docstring contaba una historia que ya no es la de ningún programa.** Venía de Slip2D
  v0.1.69, cuando el núcleo aún vivía allí. Decía tres cosas:
  1. que el procedimiento del Cuerpo de Ingenieros de 1970 lee la mitad drenada de la envolvente
     compuesta con la tensión efectiva de **después** del desembalse, y que así Bishop reproduce el
     1,35 del apéndice G del EM 1110-2-1902;
  2. que quien llama le pasa esa tensión de después del desembalse;
  3. las cifras «Appendix G 1.334 against 1.35 (−1.2 %), Pilarcitos 0.838 against 0.824».

  Slip2D lo corrigió en su código en dos pasos, y el docstring del núcleo se quedó atrás:
  - **0.1.588:** el tope drenado de Duncan, Wright y Wong (tercera etapa) le pasa
    σ'd = N/l − u, la tensión efectiva de después del desembalse (EM, G-3d, ecs. G-13 y G-14).
    Hasta la 0.1.587 le pasaba N/l, la tensión total, aunque el docstring dijera efectiva.
  - **0.1.589:** el procedimiento de 1970 la llama **en la segunda etapa**, con la tensión de
    consolidación σ'fc de la primera, y no tiene tercera etapa. Es lo que dice el EM (G-2b(2),
    G-5(2)(c)-(d), figura G-8). El 1,35 del apéndice es del Modified Swedish con fuerzas totales a
    19,4° (G-8, ejemplo 1); con Bishop y el procedimiento de 1970 sale 1,22, por debajo, que es lo
    que el propio G-8 dice de ese procedimiento («under-estimates undrained shear strength»).

  Lo comprobé en `ogr_slip2d/rapid_drawdown.py` de Slip2D en `f1913e3` (0.1.590), sin tocarlo:
  `composite_strength(tau_ff, sigma_fc, c_eff, phi_eff)` en la etapa 2 del Cuerpo y
  `composite_strength(tau_ff, sigma_d, …)` con `sigma_d -= pore_pressure` en el tope, tras los
  interruptores `CORPS_1970_COMPOSITE` y `DRAINED_CAP_EFFECTIVE`.
- **El docstring de la clase `TestCompositeEnvelope` repetía la misma historia.** El pedido no lo
  nombraba; lo encontré al buscar `composite_strength` en el repositorio. Remitía además a
  `test_drawdown_usace_v169`, que es un test de Slip2D, no de aquí.
- **El docstring nombraba un módulo de un programa** (`ogr_slip2d.rapid_drawdown.CAP_RELAXATION`).
  No es una importación y el test de capas no lo ve, pero el núcleo no nombra programas: ahora dice
  que la iteración hasta converger es cosa de quien llama.
- **Un test del núcleo falla de vez en cuando con la máquina cargada, y no por este cambio.**
  `test_api_job_progress_v029.py::TestTheExtraFields::test_a_change_of_phase_is_written_inside_the_throttle`
  falló en la primera corrida de la suite con el número 0.2.33, que compartía la máquina con las
  suites de Slip2D (`--jobs 4`), FEM2D (`--jobs 8`) y la de otro programa de la suite. Ese archivo
  solo, cinco veces seguidas con la misma carga: falló una. Con la máquina libre, la suite entera
  pasa. La razón está en el contrato de `_write_progress`: una actualización intermedia que choca
  con la lectura del padre (`Job.wait` lee `progress.json` mientras espera) se descarta sin
  reintentar, y un cambio de fase solo se salta el freno, no ese choque. El test exige que lleguen
  las cuatro fases, así que con carga a veces pierde una. **No se corrige aquí** (regla 6): hay que
  decidir si un cambio de fase reintenta como la actualización final, o si el test deja de leer
  mientras escribe. Está igual desde la v0.2.9.

## 1. Qué cambia

- `ogr_core/materials/drawdown_envelopes.py`: el docstring de `composite_strength`. Dice
  `min(tau_undrained, c' + σ'·tan φ')` con σ' = `sigma_eff` (una negativa cuenta como cero), que
  la tensión la decide quien llama, y los dos usos con su fuente: el Cuerpo de Ingenieros (1970),
  la envolvente compuesta en σ'fc (EM 1110-2-1902, apéndice G, G-2b(2), G-5(2)(c)-(d), figura G-8),
  y Duncan, Wright y Wong (1990), la drenada en σ'd = N/l − u (G-3d, ecs. G-13 y G-14). El código
  de la función no cambia.
- `tests/test_drawdown_envelopes_v167.py`: el docstring de `TestCompositeEnvelope`. Ninguna
  aserción cambia.
- `docs/consumidores.md`: sale la fila del cambio en curso.

PR 113 (`a376883`, fusionada en `07413ec`).

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada. Su código ya hace lo que el docstring dice desde su 0.1.589.
- **OGR FEM2D**: nada. No usa `composite_strength`.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1485 de 1485 |
| CI de la PR 113 (`a376883`): la suite con Python 3.11, 3.12 y 3.13, los pools en Windows y macOS, licencias, fijaciones, y OGR Slip2D y OGR FEM2D contra ese núcleo en Linux | todo en verde |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.33 y este changelog, a la vez que las de Slip2D, FEM2D y otro programa | 1484 de 1485: el test de la sección 0 |
| La misma, con la máquina libre | 1485 de 1485, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `07413ec` (regla 8), desde un
worktree de ese commit, los dos a la vez (2026-12-19):

| Qué | Resultado |
|---|---|
| OGR Slip2D `f1913e3` (0.1.590, fija `v0.2.32`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla | 8222 casos: 8220 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.33.dev0 … @ 07413ec` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `5a0ac34` (0.0.179, fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla | 2968 casos: 2965 pasan, **3 fallan**, ninguna fuga. La cabecera dice `@ 07413ec` y `DEV CORE`. Su árbol estaba limpio antes y después. Los tres, abajo |

`07413ec` tiene el `ogr_core` de esta versión. El commit que lo sigue solo cambia el número de
versión, este changelog y la fila de `docs/consumidores.md`.

Los tres fallos de FEM2D, cada archivo solo y contra el mismo núcleo, con la máquina libre:

| Test | En la suite entera | Solo |
|---|---|---|
| `test_api_analysis_v0013.py::TestCancel::test_the_default_grace_stops_between_stages` | la cancelación acabó matando el proceso (`killed: True`) | 8 de 8 |
| `test_cases_081_083_v0142.py::TestCase081::test_the_tractions_of_the_joint_against_kirsch` | `RuntimeError: the LU is singular: Generic(OutOfMemory)`, con cuatro suites en la máquina | 4 de 4 |
| `test_gui_interpret_v0015.py::TestD15::test_case_005` (el primer dibujo, tope 1,0 s) | 1,23 s | falla también: 1,17, 1,21 y 1,02 s contra este núcleo, y **1,27 y 1,23 s contra el `v0.2.26` que FEM2D fija**, sin ninguna otra suite corriendo |

Los dos primeros son de la carga. El tercero no es del núcleo: falla igual con el que FEM2D tiene
instalado. Es el mismo cronómetro que falló en la v0.2.32 (1,25 s), que entonces pasaba solo (0,65
a 0,88 s) y hoy ya no. Se le cuenta a la sesión de FEM2D; no se toca desde aquí.
