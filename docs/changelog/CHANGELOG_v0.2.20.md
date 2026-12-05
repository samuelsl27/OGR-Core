# OGR Core v0.2.20

**El pool de procesos pasa al núcleo: `ogr_core.processes`.** Lo pidió OGR FEM2D el 2026-12-05
para repartir entre procesos las pruebas de su reducción de resistencia (su spec 009, SSR), que
son análisis no lineales enteros e independientes. Lo que cualquier programa de la suite se
encuentra al abrir un pool en Windows ya estaba resuelto en OGR Slip2D, en su
`ogr_slip2d/processes.py` (sus v0.1.329 a v0.1.472) y en la regla de su `workers_for_share`
(v0.1.540, D137). Viene aquí sin nada de búsquedas: qué parte de su cálculo reparte cada programa,
y cuándo se queda en un proceso, lo decide el programa. Cambio compatible: ningún programa tiene
que cambiar nada.

## 0. Lo que se encontró

- **Con faulthandler activo, todo pool sin ventana muere, y la copia de Slip2D también.** Lo
  encontró el trabajo nuevo de la CI en Windows (sección 1): 4 de 50 tests con
  `BrokenProcessPool`. La CI pone `PYTHONFAULTHANDLER=1`; los trabajadores lo heredan, y
  `pythonw.exe`, que no tiene `stderr`, con faulthandler no llega a arrancar: sale con código 1.
  Medido aquí con Python 3.14 (con la variable, `rc 1`; sin ella, `rc 0`), y con la variable los
  mismos cuatro tests fallaban también en este PC. Antes se descartó lo otro: un diagnóstico de
  usar y tirar (la rama `diag-pythonw`, ya borrada; run 47515988842) mostró que un pool con
  `pythonw.exe` sí funciona en la CI de Windows con 3.11, 3.12, 3.13 y 3.14 sin la variable.
  - Le pasa también a `-X faulthandler`, que multiprocessing pasa a los hijos. Un
    `faulthandler.enable()` en el código no llega a ellos. Ni el núcleo ni los programas activan
    faulthandler en su código: solo las CI.
  - **OGR Slip2D lo tiene igual desde su v0.1.329** (D326): nunca se vio porque su CI solo corre
    en Linux, donde no hay `pythonw.exe`. Allí, con la variable puesta, la búsqueda en rejilla
    vuelve a un proceso y lo dice.
  - Decisión de la propietaria (opción A): con faulthandler activo, `child_executable` devuelve
    `None` y los trabajadores arrancan con `python.exe`. El pool funciona, con una ventana de
    consola por trabajador en ese caso raro, y un volcado de faulthandler tiene dónde escribirse.
- **La regla 8 encontró un cambio incompatible en la primera versión de la rama.** La entrada
  `mp.executable` → `pythonw` de la lista blanca de fugas había venido al núcleo con el módulo, y
  la suite de Slip2D (`--jobs 4 --dev-core`) dio 1 fallo de 7866: su
  `test_runner_wrapper_v1473` exige que ninguna de sus diez entradas esté también en la del
  núcleo. La lista del núcleo se queda como estaba; los tests del núcleo que abren un pool
  devuelven el ejecutable de multiprocessing (regla 5).
- **La copia de Slip2D de `workers_for_share` deja pasar un `OverflowError`** con un porcentaje
  infinito (`int(inf)`). La del núcleo lo cuenta como el 50 %, igual que lo que no es un número.
  En Slip2D no se ha tocado.
- **De `test_pool_threshold_v1386` no había nada genérico que traer.** Su parte de procesos es el
  umbral de círculos de la rejilla, que es de Slip2D.
- **La pregunta de FEM2D sobre `ogr_core.api.jobs`: no hace falta cambiarlo.** El pool se abre en
  el hijo del trabajo, que no es un demonio; mientras espera, `wait_or_stop` pregunta la parada que
  se le pase (`ctx.should_stop`) y, si la hay, avisa a los trabajadores con el evento. Si se acaba
  la gracia, `kill_tree` mata el árbol entero (`taskkill /T`, `killpg`): los trabajadores del pool
  no se quedan huérfanos.
- **Un límite que FEM2D tiene que saber.** El evento es uno para todo el pool: una prueba
  adelantada que ya corre en un trabajador no se puede parar sola; termina, o se para el pool
  entero (`discard_pool`). Una prueba que todavía está en cola sí se cancela con su `Future`.

## 1. Qué cambia

### `ogr_core.processes` (nuevo)

Con los mismos nombres que en Slip2D, para que pueda adoptarlo sin cambiar su código:

- **Trabajadores sin ventana, dentro del `.venv` y congelados**: `child_executable`,
  `venv_launcher`, `windowless_children`, `pool_context` (D326, spec 010 de Slip2D, bpo-35797), más
  la regla de faulthandler de la sección 0.
- **Un pool que se para**: `stoppable_pool(workers)` da `(pool, event)`; en el trabajador,
  `stop_requested()` y `stop_check()` (para `ogr_core.progress.watching`), que lanza
  `BatchStopped`, un `BaseException` (D384).
- **Nuevo, genérico**: `discard_pool(pool, stop)`, que pone el evento antes de cerrar, y
  `wait_or_stop(pending, should_stop=None, drop=None, poll_s=None)`, la espera de `_run_batches` de
  Slip2D: espera como `wait(FIRST_COMPLETED)`, cortando cada `poll_s` (0.25 s por defecto) para
  `checkpoint()` y `should_stop()`; si algo la para, cancela lo pendiente, llama a `drop()` y
  propaga.
- **Un pool por alcance**: `pool_scope`, `current_pool_scope`, `pooled` (V17 de Slip2D).
- **La regla del porcentaje**: `workers_for_share(percent, cpu_count=None, maximum=None)`. Redondea
  hacia abajo, nunca menos de 1, porcentaje recortado a 1–100, lo que no es un número (o es
  infinito) cuenta como el 50 %, y `maximum=None` no pone más tope que el de la máquina.

### Tests (53)

- `test_processes_venv_v0220.py`: las decisiones con carpetas falsas, el pool hecho como antes, el
  arranque de un trabajador en el `.venv`, y un pool real en un `.venv` de usar y tirar lanzado con
  `CREATE_NO_WINDOW` (solo Windows), con sus dos casos que tienen que fallar y el de
  `PYTHONFAULTHANDLER=1`. Desde `test_venv_pools_v1472` de Slip2D.
- `test_processes_stop_v0220.py`: la parada, con pools reales donde tiene que cruzar procesos.
  Desde `test_cancel_stops_workers_v1399`.
- `test_processes_scope_v0220.py`: los alcances. Desde `test_shared_pool_v1396` y
  `test_cancel_stops_workers_v1399`.
- `test_processes_share_v0220.py`: la regla y que cada argumento mueve el número (regla 7). Desde
  `test_parallel_share_v1540`.
- `tests/_process_targets.py`: el trabajo que hacen los pools reales.

Tienen dientes: sin `stop.set()` en `discard_pool`, el test de la parada tarda 60 s y falla; sin
la regla de faulthandler, sus dos tests fallan con el `BrokenProcessPool` de la CI.

### CI

- Un trabajo nuevo, **«Process pools»**, en `windows-latest` y `macos-15` con Python 3.11, que corre
  solo los archivos de `processes`. La suite entera sigue siendo la del trabajo de Linux.

### Documentación

- README.md, README.es.md y AGENTS.md nombran `ogr_core.processes`; los README dicen qué corre la
  CI en cada sistema.
- `docs/consumidores.md`: la fila de OGR Slip2D, corregida a `v0.2.19` desde su v0.1.541 (PR 74;
  sin ella el trabajo `pins` estaba en rojo).

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR FEM2D**: nada para seguir funcionando. Para su spec 009, al subir su fijación desde
  `v0.2.13` (con lo que pidan los changelog de la v0.2.14 a esta):
  - el número de procesos, `workers_for_share(percent)` con el porcentaje de su ajuste;
  - el pool, `stoppable_pool(n)` o `pool_scope().borrow(n)`; la espera,
    `wait_or_stop(pendientes, should_stop=ctx.should_stop, drop=…)` en el hijo del trabajo;
  - en el trabajador, `stop_requested()` entre pasos, o el cálculo dentro de
    `watching(stop_check)` si ya llama a `checkpoint()`;
  - si un test suyo abre un pool real sin consola en Windows, la entrada `mp.executable` en su
    lista blanca (como la de Slip2D, `to_windowless`) o devolver el ejecutable en el test.
- **OGR Slip2D**: nada hasta que lo adopte, en su sesión y cuando lo decida su propietaria.
  Entonces:
  - su `processes.py` **reexporta** el del núcleo y no lo copia: `search.py` lee
    `processes._stop`, y el alcance vive en el módulo; dos copias serían dos eventos y dos
    alcances;
  - su `workers_for_share` llama al del núcleo con `maximum=8`, y se queda con lo de «solo la
    rejilla»;
  - su entrada `mp.executable` de la lista blanca se queda;
  - con eso se le arregla lo de faulthandler (sección 0).

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite del núcleo entera, `--jobs 4` (Windows), con los números en `0.2.20` | 1238 de 1238, sin fugas |
| Los tests de `processes`, con y sin `PYTHONFAULTHANDLER=1`, con y sin consola | 53 de 53 en las cuatro |
| CI de `ccf3a66` en `main` (la fusión de la PR 75), run 47521609279 | Todo en verde. Linux, 3.11, 3.12 y 3.13: 1238 de 1238 (5 saltados, los del `.venv` real, que son de Windows). «Process pools»: Windows 53 de 53; macOS 53, 5 saltados (los mismos) |

**La regla 8**, contra `a831c5a` (el `ogr_core` de `ccf3a66`: la fusión no toca código), desde un
`git worktree` de ese commit:

- **OGR Slip2D**, suite entera con `--jobs 4 --dev-core`, offscreen, sobre su `fe5ce99` (su
  0.1.541), árbol limpio: **7866 tests, 0 fallan, 2 saltados**, sin fugas.
- **OGR FEM2D**, suite entera con `--jobs 8 --dev-core` (el `--jobs` de su `AGENTS.md` antes de
  cada commit; la regla 8 pide sin filtrar, no en serie), offscreen, sobre su `7e29fc2` (su 0.0.26
  en curso), árbol limpio y con su desarrollo en pausa: **1188 de 1188**, 0 fallan, unos 13 min.
  - Antes hubo que parar dos corridas mías: la sesión de FEM2D lanzó las suyas a la vez (13:56 y
    14:14) y cambiaba código del motor sin commit. Dos corridas del mismo programa no van a la
    vez (regla 8); la buena se lanzó cuando la propietaria puso en pausa su desarrollo.
- **La CI** de `ccf3a66`, contra los `main` de los programas (Linux): OGR Slip2D **7866 tests, 0
  fallan**, 6 saltados; OGR FEM2D **1147 de 1147**.
