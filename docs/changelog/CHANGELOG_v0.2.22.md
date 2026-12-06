# OGR Core v0.2.22

**Tantos procesos como quepan en la memoria.** `ogr_core.processes` tiene tres funciones nuevas:

- `available_memory()`: la memoria libre de la máquina.
- `peak_memory()`: el pico de memoria del proceso que la llama.
- `workers_for_memory(workers, per_worker_bytes, reserve=0.2)`: el número de procesos de
  `workers_for_share`, recortado a los que caben en la memoria libre.

Solo usan `ctypes` y la biblioteca estándar. Es un cambio compatible: no cambia nada de lo que ya
había.

Lo pidió OGR FEM2D el 2026-12-05, por su spec 009, parte D. Con su caso 017 (11 488 T6), la
reducción de resistencia gastaba 2,3 GB por proceso, y 16 procesos se quedaban sin memoria
(`BrokenProcessPool`).

## 0. Lo que se encontró

- **En Windows, el pico que pidió FEM2D cuenta los búferes de BLAS.** `PeakPagefileUsage` es la
  memoria privada **comprometida**, se escriba o no. Un trabajador nuevo marcaba unos 800 MB antes
  de hacer nada. Medido en este PC (32 procesadores lógicos, NumPy 2.5.5), en un proceso limpio:

  | Momento | Pico en uso (`PeakWorkingSetSize`) | Pico comprometido (`PeakPagefileUsage`) |
  |---|---|---|
  | Python solo | 16 MB | 9 MB |
  | Tras `import numpy` | 28 MB | 756 MB |
  | Tras `import scipy.sparse.linalg` | 58 MB | 1519 MB |
  | Lo mismo con `OPENBLAS_NUM_THREADS=1` | 54 MB | 40 MB |

  NumPy y SciPy traen cada uno su OpenBLAS, y cada uno reserva un búfer por hilo. Con 32 hilos
  son unos 1,5 GB comprometidos por proceso, casi sin usar. Es probable que los 2,3 GB por proceso
  de FEM2D incluyan esos 1,5 GB. Además, sus trabajadores no limitan los hilos de BLAS: con 16
  procesos son 16 × 32 hilos (sección 2).
- **En Windows, lo que hace fallar a un proceso es el compromiso, no la memoria física.** Windows
  no mata un proceso cuando se acaba la memoria física: pagina a disco. Lo que hace fallar una
  reserva es llegar al límite de compromiso. La memoria comprometida y nunca escrita cuenta para
  ese límite y no para la física. En este PC, al medirlo: memoria física libre (`ullAvailPhys`)
  27,0 GB y compromiso libre (`ullAvailPageFile`) **23,2 GB**. El pedido comparaba con la física,
  que aquí no era el límite. Por decisión de la propietaria del 2026-12-05, `available_memory()`
  da en Windows **la menor de las dos**: así evita tanto un pool que pagina como un pool que se
  rompe.
- **`ru_maxrss` no tiene las mismas unidades en todos los sistemas**: kibibytes en Linux y los BSD,
  bytes en macOS. Se convierte según el sistema, y lo comprueba un test.
- **El pico es el de toda la vida del proceso, no el de una tarea.** Ni Windows ni `getrusage`
  dejan ponerlo a cero. Un trabajador que ya ha corrido varias tareas devuelve la mayor. Para
  dimensionar un pool, esto queda del lado seguro.

## 1. Qué cambia

`ogr_core/processes.py`, sección «How much memory»:

- `available_memory(platform=None) -> int | None`: la memoria libre para un proceso más, en
  bytes. En Windows, `min(ullAvailPhys, ullAvailPageFile)` de `GlobalMemoryStatusEx`. En Linux,
  `MemAvailable` de `/proc/meminfo`, que viene en kB. En macOS, las páginas libres más las
  inactivas de `vm_stat`, por el tamaño de página de su cabecera; las especulativas quedan fuera.
  Da None si el sistema es desconocido o si la lectura falla. Es la memoria libre **en el momento
  de preguntar**: lo que ocupan los trabajadores de un pool vivo ya no cuenta.
- `peak_memory() -> int | None`: en Windows, `PeakPagefileUsage` de `GetProcessMemoryInfo`, es
  decir, memoria comprometida, comparable con el compromiso libre. En Unix,
  `resource.getrusage(RUSAGE_SELF).ru_maxrss` en bytes, es decir, memoria residente.
- `workers_for_memory(workers, per_worker_bytes, reserve=0.2, available=None) -> int`: calcula
  `min(workers, floor(libre × (1 − reserve) / per_worker_bytes))`, y nunca da menos de 1.
  - Con `available=None` pregunta a `available_memory()`.
  - No recorta nada si la memoria libre no se conoce, o si `per_worker_bytes` no es un número
    finito mayor que 0, porque entonces el programa todavía no ha medido una tarea.
  - `reserve` se limita a 0–1; si no es un número finito, vale lo de por defecto (0,2).
- Las llamadas a Windows usan su propio `ctypes.WinDLL`, para que los tipos que se declaran aquí
  no lleguen al `ctypes.windll` que comparte el resto del proceso.
- `tests/test_processes_memory_v0222.py`: 20 tests.
  - Los lectores, sobre textos de `/proc/meminfo` y de `vm_stat` escritos a mano, con el valor
    calculado a mano. La CI corre los tests de los pools también en macOS
    (`Process pools (macos-15)`), así que allí `vm_stat` se lee de verdad.
  - Las unidades de `ru_maxrss`.
  - La memoria libre de esta máquina: mayor que 0 y no mayor que el total, leído de otro campo
    (`ullTotalPhys` en Windows, `MemTotal` en Linux, `sysctl hw.memsize` en macOS). Un sistema
    desconocido o una lectura que falla dan None.
  - En Windows, la menor de las dos, y cada una de ellas mueve el resultado.
  - Un pool real (regla 1): un trabajador reserva 256 MiB escritos, y su pico sube al menos eso
    menos un 5 %. En Linux, esto prueba también los kibibytes de `ru_maxrss`. En macOS solo
    prueba que no se lee de menos: un pico en bytes multiplicado por 1024 también pasaría, y eso
    lo cubre el test de las unidades.
  - El número de procesos (regla 7): cada argumento lo mueve, con casos calculados a mano, por
    ejemplo 32 GiB libres, 2,3 GiB por proceso y un 20 % de reserva dan 11. Nunca baja de 1, y lo
    que no se puede comprobar no se recorta.
  - `tests/_process_targets.py` tiene la tarea del pool, `peak_around`.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR FEM2D**: nada obliga. Para usarlo, sube la fijación a `v0.2.22`. Después:
  - cada trabajador devuelve `peak_memory()` con su prueba;
  - tras la primera prueba de cada SSR, el número de procesos pasa a ser
    `workers_for_memory(workers_for_share(...), pico_medido)`;
  - **la memoria libre se pregunta antes de abrir el pool**, o se suman los trabajadores que ya
    están vivos, porque los suyos ya no cuentan como libres;
  - **se recomienda arrancar los trabajadores con un solo hilo de BLAS**
    (`OPENBLAS_NUM_THREADS=1`, y `OMP_NUM_THREADS` y `MKL_NUM_THREADS`, que su `poc/benchmark.py`
    ya usa como `ONE_THREAD`). Tiene que estar en el entorno antes de que el trabajador importe
    NumPy. Le quitaría unos 1,5 GB comprometidos por proceso en este PC y el exceso de hilos
    (16 × 32). Puede que solo con eso el 017 quepa con 16 procesos. Si se hace, que se mida el
    tiempo de una SSR antes y después: un solo hilo por proceso puede ser más lento si el pool es
    pequeño. Que el núcleo lo haga en `stoppable_pool` sería otro cambio; está anotado en
    `docs/consumidores.md`.
  - Su retroceso actual (`_Pool.halve` ante `BrokenProcessPool`) puede quedarse como red.
- **OGR Slip2D**: nada. No usa estas funciones.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| `tests/test_processes_memory_v0222.py` | 20 de 20 |
| Suite del núcleo entera, `--jobs 4` (Windows), en `7fdcaf4` | 1281 de 1281, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.22 y este changelog | 1281 de 1281, código 0 |

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR Slip2D `5e0ae2a` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `7fdcaf4` (2026-12-05, terminó a las 23:20) | 7903 casos: 7901 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.22.dev0 … @ 7fdcaf4` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `bfc65f8` (fija `v0.2.20`) **entera**, con `--jobs 8` (su `AGENTS.md`), `--dev-core` y fuera de pantalla, contra `7fdcaf4`, a la vez que la de Slip2D (2026-12-05, terminó a las 23:27) | 1312 de 1312, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.22.dev0 … @ 7fdcaf4` y `DEV CORE`. Su sesión dejó el árbol limpio y en pausa antes de la corrida, a petición de la propietaria |

`7fdcaf4` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo añaden este
changelog, la fila de `docs/consumidores.md` y el número de versión, y corrigen el test de la
memoria libre en macOS (abajo).

**Corregido tras la primera CI de la PR 82.** El changelog y el test decían que macOS no estaba
en la CI, pero el trabajo `Process pools (macos-15)` corre los tests de los pools, y allí pasaron
todos: el pool real y `available_memory()` con `vm_stat`, que de otro modo se habría saltado. Solo
se saltaba «mayor que 0 y no mayor que el total», porque el test no sabía leer el total en macOS.
Ahora lo lee de `sysctl hw.memsize`. No cambia nada de `ogr_core`.
