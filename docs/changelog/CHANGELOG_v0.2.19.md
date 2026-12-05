# OGR Core v0.2.19

**El comentario de los ajustes de procesos dice que el reparto es de la búsqueda en rejilla (D137
de OGR Slip2D).** Solo un comentario: ningún valor por defecto, ni la serialización, ni un test, ni
un número. Lo pidió la sesión de Slip2D desde su 0.1.540 (`referencias\_traspaso_ogr-core_0.1.540`
en su repositorio), sin prisa: sale con esta etiqueta porque es la siguiente.

## 0. Lo que se encontró

- **El comentario prometía más de lo que hace el código.** Encima de `parallel_search` y
  `parallel_cpu_percent` (`AdvancedSettings`, `ogr_core/project/settings.py`) decía «parallel
  surface search» y «the search», como si todas las búsquedas repartieran su trabajo en procesos.
  La sesión de Slip2D lo re-midió con su 0.1.539: `_worker_count` tiene una sola llamada, la de
  `GridSearch`, y de las ocho búsquedas de `build_search`, ejecutadas con un espía, solo la rejilla
  consulta el ajuste. Las otras siete (Slope, Auto Refine en sus dos familias, Block, Path, Simulated
  Annealing y Particle Swarm) corren en un proceso digan lo que digan estos campos.
- **La regla vive en el programa, no aquí.** Desde su 0.1.540, Slip2D la tiene en un solo sitio
  (`ogr_slip2d.search.workers_for_share`, con `PARALLEL_SEARCH_METHODS = {"grid"}`), y su diálogo
  de ajustes la pregunta en vez de copiarla. El núcleo no reparte nada: guarda los dos campos y no
  promete nada a otro programa. El comentario lo dice así (decisión de la propietaria, opción B de
  la ficha).
- **La CI de los programas vuelve a estar verde.** Las de la PR 68 a la 70 (v0.2.18 y lo que la
  siguió) daban rojo en «OGR Slip2D against this core» por un solo test de Slip2D,
  `test_gc_guard_v1302.py::TestTheGuard::test_without_it_the_worker_destroys_it`, que el changelog
  de la v0.2.18 ya apuntaba como suyo. Lo resolvió Slip2D en su 0.1.539 (`30ae481`): era PySide6
  6.12.1 en Linux (PYSIDE-3473: un diálogo recolectado en un hilo secundario ya no se destruye
  allí, sino en el principal), y solo cambiaba el control del test, no la guarda. Con el `main` de
  Slip2D de hoy, la CI de `222ec0c` pasa entera (sección 2).

## 1. Qué cambia

### D137 — el comentario de `parallel_search` y `parallel_cpu_percent` (`d1e889b`)

- `ogr_core/project/settings.py`: el comentario de `parallel_search` dice que los dos campos son
  de la búsqueda en rejilla y de ninguna otra, dónde vive la regla en Slip2D desde su 0.1.540 y que
  el núcleo no promete nada a otro programa; el de `parallel_cpu_percent`, «a Grid Search» en vez
  de «the search». El resto del comentario (procesos y no hilos, el 50 % medido) no cambia.
- `docs/consumidores.md`: la fila de D137 sale de «Cambios del núcleo en curso», porque ya está en
  una versión etiquetada.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada. Su parte de D137 ya está en su 0.1.540. La carpeta de traspaso
  (`referencias\_traspaso_ogr-core_0.1.540`) se puede borrar con el OK de la propietaria.
- **OGR FEM2D**: nada. No lee `parallel_search` ni `parallel_cpu_percent`.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite del núcleo entera, `--jobs 4` (Windows), con los números en `0.2.19` (el commit de la versión) | 1185 de 1185, sin fugas |
| CI de `222ec0c` en `main`, run 47451889177 (Linux), suite del núcleo con Python 3.11, 3.12 y 3.13 | 1185 de 1185 |

Entre `222ec0c` y la etiqueta, el código de `ogr_core` no cambia: el commit de la versión toca los
dos números, este changelog y la fila de `docs/consumidores.md`.

**La regla 8.**

- **OGR Slip2D**, suite entera con `--jobs 4 --dev-core` contra `222ec0c`, offscreen, corrida por
  su sesión el 2026-12-05 sobre su `e1a03d9` (posterior a su 0.1.540): **7866 tests, 0 fallan, 2
  saltados**, sin fugas.
  - El trabajo «OGR Slip2D against this core» de la CI de `222ec0c` (Linux, el mismo `e1a03d9`):
    7866 tests, 7860 pasan, **0 fallan**, 6 saltados. Es la primera CI verde de Slip2D aquí desde
    el 2026-11-29 (sección 0).
- **OGR FEM2D**, suite entera con `--dev-core` (su comando: offscreen, sin `--jobs`) contra
  `222ec0c`, corrida desde esta sesión el 2026-12-05 sobre su `9bd87f6` (su 0.0.25), en cuanto
  terminó la corrida que su sesión tenía en marcha: **1147 de 1147**, 0 fallan (unos 25 min).
  Su árbol tenía siete archivos preparados sin commit, todos de documentación y especificación
  (su `CHANGELOG_v0.0.25.md`, el plan, la hoja de ruta y las specs 008, 009 y 011), ninguno de
  código.
  - El núcleo se midió desde un `git worktree` de `222ec0c` y no desde la rama de esta versión,
    porque con `0.2.19` (sin `.devN`) `--dev-core` no lo acepta. El código de `ogr_core` es el
    mismo; la cabecera del runner lo nombra: `shared: ogr_core 0.2.19.dev0 … core-222ec0c\ogr_core
    @ 222ec0c`.
  - El trabajo «OGR FEM2D against this core» de la CI de `222ec0c` (Linux, su `d75a2bc`, su
    0.0.23): **1134 de 1134**, sin fallos.
