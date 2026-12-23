# OGR Core v0.2.34

**Dos pedidos de OGR Slip2D (sus fichas D510 y D506, diseños aprobados el 2026-12-22): el deshacer
conserva los objetos del modelo, y una columna con suelo en su base pesa siempre.**

Es un cambio compatible: ninguna firma pierde nada y el formato `.ogr` no cambia. El segundo puede
mover un factor de seguridad (sección 0).

## 0. Lo que se encontró

- **Tras deshacer una instantánea, el proyecto tenía otros objetos (D510).** `SnapshotCommand`
  reponía copias de todos los atributos capturados, hubieran cambiado o no.
  `AddBoundaryCommand.undo` busca su contorno por identidad (D445) y ya no lo encontraba: el paso
  salía de la pila, la ventana decía «Deshecho» y el contorno se quedaba. Pasaba también con un paso
  fallido por medio. Buscarlo por id no sirve: al rehacer, el contorno vuelve en y = 5 y no en
  y = 0, porque el comando repone su objeto, que el guion modificó.
- **Comparar solo el contenido no basta para saber qué cambió un paso.** Un guion que rehace los
  contornos iguales y cambia un ajuste dejaba puestos los contornos nuevos, y volvía el mismo
  fallo. Al reponer cuenta también que los objetos sean otros; eso no sale en `kept`.
- **Conservar la malla dejaba vieja la caché del agua embalsada.** Su clave
  (`ogr_core/hydraulic/ponded_water.py`) usa `id(mesh)` y el número de nodos. Con copias, el id
  cambiaba al deshacer; con el mismo objeto, deshacer un guion que movió nodos dejaba el agua de la
  malla movida. `restore_state` la vacía.
- **Slip2D borra un contorno con un `MacroCommand`** (los enlaces de los materiales y el contorno):
  la pila devuelve el macro, así que `missing` solo en el hijo no habría llegado a la ventana.
- **Una dovela entera podía pesar 0 (D506).** El techo es la cota media del terreno sobre la dovela
  (v0.1.96) y el material se busca en la vertical de su centro. Donde el terreno sube bruscamente,
  una columna de una sola banda tiene su punto medio en el aire y ninguna banda debajo de la que
  tomar el material (v0.1.143). Con un solo material no pasaba: partir el terreno en dos materiales
  iguales cambiaba el peso.
- **Medido en el ejemplo 2 de Hammah et al. (2005)**, con el guion de Slip2D
  (`medir_peso_dovela_D506.py`), que compara cada peso con γ por el área de la dovela: la dovela 1
  pasa de 0 a 1,219 kN/m, que es su γ·área, y el factor de Bishop de 0,944491 a 0,945817 (+0,14 %).
  Las demás dovelas no cambian.
- **En el banco de Slip2D**, según su censo (199 de 202 modelos medidos), cambia el factor crítico
  de dos, el 105 (`modelo_umo`) y el 109, porque la búsqueda pasa por otras superficies. La tabla
  está en su ficha D506.
- **Encontrado y sin tocar** (regla 6):
  - `RemoveBoundaryCommand.undo` añade su contorno aunque `execute` no hubiera quitado ninguno.
    `missing` lo avisa al rehacer; el deshacer lo sigue poniendo.
  - `_loading_bands` (`excess_pore_pressure.py`), el espejo de `_column_weight` para el exceso de
    presión B̄, no cuenta las bandas en el aire (v0.1.143, a propósito). Una columna que ahora pesa
    por D506 sigue sin generar exceso ahí.

## 1. Qué cambia

- `ogr_core/project/commands.py`:
  - `capture_state` devuelve un `CapturedState`: el diccionario de copias de siempre y, en `refs`,
    los objetos de los que salen.
  - `restore_state` pone el contenido en esos mismos objetos. Un tipo congelado, con `__slots__` o
    derivado de uno compilado se repone con una copia, y un estado sin `refs`, también.
  - Deshacer, rehacer y la vuelta atrás de un paso fallido reponen solo lo que el paso cambió.
    `kept` solo nombra atributos cuyo contenido cambió el paso.
  - `Command.missing`, `False` por defecto: el último deshacer o rehacer no encontró lo que tenía
    que quitar. Lo ponen `AddBoundaryCommand.undo` y `RemoveBoundaryCommand.execute`;
    `MacroCommand.missing` responde por sus hijos.
- `ogr_core/loads/overburden.py`: en `_column_weight`, si ninguna banda encuentra material, se usa
  el de la base de la columna. Si tampoco hay, 0. El techo, las bandas y la regla del agua no
  cambian. Lo leen también el Ru y la tensión sobre los soportes.
- `docs/consumidores.md`: OGR Slip2D fija `v0.2.33` desde su v0.1.591 (`e3454f4`).
- Tests: `test_undo_keeps_objects_v0234.py` y `test_column_without_material_v0234.py`, 34 casos.
  Contra la v0.2.33 fallan 24. Los otros 10 protegen lo que no debía cambiar: nueve se han
  comprobado rompiendo a propósito lo que protegen, y el décimo comprueba el caso de partida.

PR 116 (`54b6fa7`, fusionada en `4ed8534`).

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada para seguir funcionando. Para que la ventana no diga «Deshecho» cuando no se
  quitó nada, `_report_history_step` lee `cmd.missing`; vale también para un macro. Sus factores
  pueden moverse donde una columna pesaba 0.
- **OGR FEM2D**: nada. No usa las instantáneas ni el peso de columna.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1519 de 1519, código 0, sin fugas |
| CI de la PR 116 (`54b6fa7`): la suite con Python 3.11, 3.12 y 3.13, los pools en Windows y macOS, licencias, fijaciones, y OGR Slip2D y OGR FEM2D contra ese núcleo en Linux | todo en verde; el trabajo de OGR FEM2D, a la segunda (abajo) |
| Suite del núcleo entera, `--jobs 8` (Windows), con el número 0.2.34 y este changelog | 1519 de 1519, código 0, sin fugas |

Los programas, con su comando de publicar y `--dev-core`, contra `54b6fa7` (regla 8), con otras
suites en la máquina (2026-12-23):

| Qué | Resultado |
|---|---|
| OGR Slip2D `0588adc` (0.1.598, fija `v0.2.33`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla | 8270 casos: 8268 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. Su árbol estaba limpio antes y después |
| OGR FEM2D `5a0ac34` (0.0.179, fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla | 2968 casos: 2966 pasan, **2 fallan**, ninguna fuga. Su árbol estaba limpio antes y después. Los dos, abajo |

`54b6fa7` tiene el `ogr_core` de esta versión, salvo el número.

Los dos fallos de FEM2D ya salieron en la v0.2.33:

| Test | En la suite entera | Solo |
|---|---|---|
| `test_api_analysis_v0013.py::TestCancel::test_the_default_grace_stops_between_stages` | la cancelación acabó matando el proceso (`killed: True`) | 8 de 8 |
| `test_gui_interpret_v0015.py::TestD15::test_case_005` (tope 1,0 s) | 1,007 s | 1,34 y 1,19 s contra este núcleo; contra el `v0.2.26` que FEM2D fija, 1,31 s una vez y pasa la otra |

El primero es de la carga. El segundo es un cronómetro al borde de su tope, que falla también con el
núcleo que FEM2D tiene instalado.

En la CI, la primera corrida de FEM2D dio 2967 de 2968: `test_one_and_four_processes`
(`test_ssr_run_v0026.py`) pide cuatro procesos y acabó con menos. FEM2D los reduce a propósito
cuando no caben en la memoria libre o cuando uno muere; el registro no dice cuál de las dos fue. El
reparto (`ogr_core/processes.py`) es el de la v0.2.33. Repetido el trabajo entero sobre el mismo
commit, en verde; en Windows pasó en la suite entera y dos veces solo.
