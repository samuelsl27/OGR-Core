# OGR Core v0.2.40

**Los trabajos en subproceso se cancelan enseguida y dicen por qué se rechazaron.** Son los puntos 11 bis, 11 ter y
14 del pedido de OGR FEM2D del 2026-12-30.

Ningún cálculo cambia por subir la fijación.

## 0. Lo que se encontró

- **Cancelar un trabajo tardaba lo que tardara `taskkill`**: 1,3 s con 786 procesos abiertos y de 2,1 a 2,8 s con
  unos 1400. Un trabajo más corto acababa antes de que lo mataran y quedaba `done` tras pedir su cancelación. Es la
  causa probable de los cinco fallos de la suite de OGR FEM2D que cuenta `CHANGELOG_v0.2.39.md`.
- **Un trabajo así decía dos cosas a la vez**: `state: done` y `killed: True`.
- **Un rechazo podía perder su motivo.** Si los `problems` de la excepción llevaban objetos propios del programa, el
  informe del error no se podía escribir en JSON y el trabajo acababa como `crashed`, con un «ended without
  reporting a result» y el motivo solo en el registro.
- **Matar rápido quita un margen que nadie había pedido**: mientras `taskkill` terminaba, los procesos soltaban sus
  archivos, y lo que sigue a una cancelación es borrar la carpeta. Por eso ahora se espera a que hayan acabado.

## 1. Qué cambia

- **`ogr_core/api/jobs/_wintree.py`** (nuevo, solo Windows, con la biblioteca estándar): lee la tabla de procesos,
  para el del trabajo y después lo que haya abierto, vuelve a leerla hasta que no sale nada nuevo y espera a que
  hayan acabado, 5 s como mucho.
  - Windows reutiliza los números de proceso. Cada uno se sujeta antes de decidir, y solo cuenta como hijo si se creó
    después que su padre y antes de leer la tabla.
  - `kill_tree` usa `taskkill` solo si no se puede así. Fuera de Windows no cambia nada.
- **`Job.killed` es `False` si el trabajo ya había escrito cómo acababa** cuando le llegó la orden. `state` no cambia.
- **Un problema que JSON no sabe escribir llega como su texto**, y un número no finito como `"nan"` o `"inf"`. Si ni
  siquiera tiene texto, se pierde la lista y no el error. **El resumen de un resultado se sigue escribiendo de forma
  estricta**: ahí, un valor que no se puede escribir es un defecto que hay que ver.
- **`correlate_pair` cita entero a Iman y Conover (1982).** La referencia se comprobó en fichas bibliográficas; el
  artículo no se ha leído.
- `tests/test_api_jobs_cancel_v0240.py`: 13 casos.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR FEM2D**: nada. Puede volver a poner sus `Problem` en los detalles, pero llegarían como texto: los
  diccionarios que pasa desde su v0.0.186 dicen más.
- **OGR Slip2D**: nada. Tiene su propia copia de los trabajos (`ogr_api/jobs/`), con el mismo `taskkill` y la misma
  escritura de `problems`: **este arreglo no le llega** mientras no use la del núcleo.

## 3. Pruebas

- **Tiempo de `Job.cancel`** con un trabajo que abre un proceso que abre otro, ocho veces cada uno y con 786 procesos
  abiertos: mediana de 0,09 s (máximo 0,09) frente a 1,28 s con `taskkill` (máximo 1,39).
- **Los tests distinguen**: con el código de antes fallan cuatro de los 13, los de `taskkill`, `done` con `killed`,
  el problema que es un objeto y el que no tiene texto.
- **Solo muere lo que abrió el trabajo**: con la misma tabla falsa, que nombra al trabajo como padre de otro
  proceso, el que es más viejo que él sigue vivo y el más joven muere.
- **Los cinco tests de OGR FEM2D** (`fea2c01`), en sus tres archivos: pasan tres de tres veces con este núcleo. Ese
  día, con menos procesos abiertos, **también pasaron con la v0.2.36**, una vez: que pasen no demuestra el arreglo.
  Lo demuestran el tiempo medido y el test que comprueba que no se llama a `taskkill`.
- **La suite entera de OGR FEM2D** (`fea2c01`, 0.0.188, `--jobs 4 --dev-core`) contra `73d699a`, en Windows, el
  2026-12-30: 3055 casos, 3050 pasan, 5 fallos, sin fugas. **No son los cinco de la v0.2.39**, que pasan.
  - Dos esperan que un cálculo cancelado se pare solo dentro de su margen, y lo hubo que matar:
    `test_cancel_stops_it_and_the_window_goes_on` y `test_the_summary_waits_for_the_answer`. **Fallan igual con la
    v0.2.36 instalada**, en una de las repeticiones, así que no son de este cambio.
  - Tres miden el tiempo que tarda en dibujar la ventana, que no pasa por el código de los trabajos: los dos
    `test_case_005` y `test_it_does_not_stand_still_with_thousands_of_iterations`.
  - Repetidos sus cuatro archivos, alternando los dos núcleos: con este, tres fallos en la primera vuelta y ninguno en
    las dos siguientes; con la v0.2.36, dos en la primera y ninguno en las otras dos. Los `test_case_005` solo han
    fallado con este núcleo. Van y vienen, como lo que depende de la carga del equipo, pero la causa no se ha medido.
- **La suite entera de OGR Slip2D** (`fcbbbfca`, 0.1.633, copia limpia, `--jobs 4 --dev-core`) contra `f35310e`, en
  Windows, el mismo día: 8669 casos, 8666 pasan, 1 fallo, 2 saltados (uno es de POSIX y el otro, de otra versión de
  Python), sin fugas. Falla `test_the_same_counters` (`test_slope_limit_refusals_v1261.py`): la búsqueda en paralelo
  volvió esa vez a un solo proceso. Repetido pasa tres de tres veces, y su archivo entero también. Slip2D no usa los
  trabajos del núcleo, lo único que cambia aquí además de una cita; ese día corrían otras dos suites en el equipo, y
  la causa no se ha medido.
- **La CI de la PR 145**, con este código: los nueve trabajos en verde, con las suites de los dos programas en Linux y
  los conjuntos de procesos en Windows y en macOS.
- **La suite de este repositorio**, con el número 0.2.40 y `--jobs 4`: 1688 de 1688, sin fugas.
