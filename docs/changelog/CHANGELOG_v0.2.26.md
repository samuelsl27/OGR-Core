# OGR Core v0.2.26

**El transitorio guarda en un nudo entre dos materiales el agua que guardan sus elementos.**
`TransientSeepageSolver` monta ahora el almacenamiento y el agua almacenada de cada nudo elemento
a elemento, cada uno con su material. Hasta la v0.2.25 tomaba el material del primer elemento que
encontraba. La API no cambia, y es un cambio compatible.

Lo encontró OGR FEM2D el 2026-12-09, al validar la consolidación de una columna de dos capas (su
spec 018, caso 044, GW-18 de su manual de verificación). Lo midió y lo reportó en su
`pedido_ogr_core_018.md`, sin tocar el núcleo. La propietaria aprobó pedir el arreglo y dio el OK
al plan el 2026-12-09.

## 0. Lo que se encontró

- **`_node_props` no hacía lo que decía.** Su docstring decía que daba las propiedades de cada nudo
  «averaged over the elements sharing it». En realidad daba las del primer elemento que lo contiene.
  `_step` (la diagonal de almacenamiento y el término de la forma mixta) y `stored_water`
  multiplicaban esas propiedades por **toda** la masa concentrada del nudo, la suma de A_e/3 de
  todos sus elementos. En un nudo entre dos materiales el almacenamiento era m_i·C(primero), y no
  Σ_e (A_e/3)·C_e(P_i). El agua almacenada W tenía el mismo fallo.
- **El solver cuadraba consigo mismo, pero no con el agua del dominio.** Medido aquí antes del
  arreglo, con un paso de 100 s en una columna de 1 × 2 m con dos capas (Ss 1e-3 abajo, 1e-2
  arriba) cuyos nudos de la interfaz tomaban la capa de abajo:

  | Qué | m³ |
  |---|---|
  | dt × caudal neto entrante | 0,0027368 |
  | Cambio de `stored_water` | 0,0027368 |
  | Cambio de la integral de W, elemento a elemento | **0,0033684** (+23 %) |

  Las dos primeras usan el mismo almacenamiento equivocado, así que coinciden. Por eso el balance
  de masa del solver no lo veía.
- **Medido por FEM2D** en el caso 044 (k y mv de 1 y 10, el mismo cv), frente a la solución exacta
  por autofunciones. Es el error máximo de ue/u0, con T3 uniformes y 50 pasos por fase. Su columna
  «media por área» sustituía `_node_props`, en un solo proceso, por el Ss medio por área de los
  elementos del nudo:

  | Caso | h | v0.2.24 | Media por área | v0.2.26 |
  |---|---|---|---|---|
  | A sobre B, t = 1 | 0,05 m | 0,21 % | 0,03 % | 0,03 % |
  | B sobre A, peor instante | 0,05 m | 0,96 % | 0,35 % | 0,35 % |
  | A sobre B, t = 1 | 0,025 m | 0,06 % | 0,03 % | 0,03 % |
  | B sobre A, peor instante | 0,025 m | 0,31 % | 0,34 % | 0,34 % |

  La columna v0.2.26 se ha medido aquí con el montaje de FEM2D (`tests/_cases_018.py`, `measure_044`)
  y este núcleo por `PYTHONPATH`. Coincide con su «media por área» en todos los instantes que
  imprime. Con h = 0,025 el peor instante del caso B sobre A sale un poco peor que con el núcleo
  viejo, 0,34 % frente a 0,31 %. Ahí manda el error en el tiempo (50 pasos por fase), y el error
  viejo de la interfaz lo compensaba en parte.
- **Con más pasos se ve la diferencia** (columna de dos capas, h = 0,05, 1600 pasos hasta t = 1).
  Es el error máximo de e/e0 en t = 0,25, 0,5 y 1:
  - con el núcleo viejo, 1,1e-2 (capa rígida arriba) y 2,7e-2 (capa blanda arriba). Ese error no
    bajaba con el paso de tiempo: con 400 pasos era el mismo;
  - con el arreglo, 2e-4 y 1,8e-3, y baja con la malla y con el paso.
- **`_auto_time_steps` ya estaba bien**: lee k y el almacenamiento elemento a elemento, toma el
  mayor k y el menor almacenamiento, y no pasa por `_node_props`. No cambia.
- **Nadie fuera del núcleo usaba `_node_props`.** Lo busqué en OGR Slip2D y OGR FEM2D: solo la
  parchea el script de comprobación de FEM2D (`comprobaciones/nodeprops_044.py`), que deja de
  funcionar tal cual con esta versión (sección 2).

## 1. Qué cambia

- **`_node_storage()`** (nuevo) da, para cada nudo, una tupla de pares `(propiedades, peso)`, una
  por cada juego de propiedades de sus elementos, en el orden en que aparecen. El peso es la suma
  de lo que cada elemento de ese material aporta a la masa concentrada del nudo: A/3 en el plano y
  A (2 r_i + r_j + r_k)/12 en axisimetría. Esos pesos (`_element_weights`) se guardan con el sello
  de la malla, como la masa concentrada, y se olvidan al cambiar `axisymmetric`.
- **`_step`** monta C_i = Σ w·C(P_i) en la diagonal y Σ w·(W(P_i) − W_old) en el término de la
  forma mixta. **`stored_water`** suma Σ w·W(P_i). En el plano y saturado, W es lineal en cada T3 y
  `stored_water` es la integral exacta de W sobre la malla.
- **Un nudo de un solo material** recibe un único par. Su peso se suma sobre los mismos elementos,
  en el mismo orden y con la misma expresión que `_lumped_mass`, y el paso hace con él las mismas
  operaciones que antes. **Da lo mismo bit a bit.**
- **Dos materiales con propiedades iguales cuentan como uno** (se comparan con `==`). Su
  almacenamiento es la misma función. OGR Slip2D da a cada material su propio
  `HydraulicProperties()`, así que un proyecto con varios materiales y la misma hidráulica sigue
  dando lo mismo bit a bit.
- `_node_props` desaparece.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada en el código. Al subir la fijación cambian los transitorios con materiales
  de hidráulica distinta en los nudos de sus interfaces: el agua que guardan pasa a ser la correcta.
  Con un solo material, o con materiales de la misma hidráulica, da lo mismo bit a bit.
  Resultado de su suite contra este núcleo: sección 3.
- **OGR FEM2D**: nada le obliga. Al subir la fijación puede volver a medir el caso 044: debería
  salir lo que su columna «media por área» ya da (sección 0). `comprobaciones/nodeprops_044.py`
  parchea `_node_props`, que ya no existe. Si se quiere volver a correr, la columna «núcleo» es la
  de esta versión y la sustitución sobra.

## 3. Pruebas

`tests/test_transient_storage_per_element_v0226.py`, 15 tests. Las referencias son externas
(regla 1):

- **Una identidad, el balance de masa.** En el plano y saturado, el cambio de la integral de W en un
  paso, elemento a elemento con su propio Ss, es dt × el caudal neto entrante a 1e-9, y
  `stored_water` es esa integral a 1e-12.
- **Una solución cerrada**: la disipación de un exceso uniforme en una columna de dos capas con el
  mismo cv, drenada arriba e impermeable abajo. Se obtiene por separación de variables en un medio
  compuesto (Carslaw y Jaeger 1959), y la deducción está en el test. La referencia se comprueba
  antes por su cuenta:
  - con las dos capas iguales da la serie de Terzaghi (1923);
  - con dos espesores iguales, sus autovalores son los cerrados, λh = mπ ± atan(√(k1/k2)).

  Con h = 0,05 y 1600 pasos, el error máximo en t = 0,25, 0,5 y 1 queda por debajo de 3e-3 con la
  capa rígida arriba y con la blanda arriba.
- **Un solo material da lo de la v0.2.25 bit a bit.** El código viejo está copiado en el test. En
  cada resolución lineal de cuatro pasos se compara la diagonal y el término de la derecha que se
  montan, además de `stored_water`. Se hace en el plano y en axisimetría, saturado y con un nivel
  freático que baja (nudos no saturados). Dos materiales con propiedades iguales dan las mismas
  alturas, bit a bit, que uno.
- **Los pesos axisimétricos** de cada material en cada nudo son las integrales de N_i r sobre sus
  elementos y suman la masa concentrada.
- **Controles.** Con el almacenamiento de la v0.2.25 (el primer elemento con toda la masa) el
  balance falla en más del 10 % y la columna de dos capas, en más de 3 × la tolerancia. Con el
  `seepage.py` de antes fallan 7 de los 15: los dos del balance, los dos de
  la columna y los tres que llaman a `_node_storage`.

| Qué | Resultado |
|---|---|
| `tests/test_transient_storage_per_element_v0226.py` | 15 de 15 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el arreglo (`b518cc7`) | 1350 de 1350, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.26 y este changelog | 1350 de 1350, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `b518cc7` (regla 8):

| Qué | Resultado |
|---|---|
| OGR Slip2D `9b07117` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (2026-12-09) | 7934 casos: 7932 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.26.dev0 … @ b518cc7` y `DEV CORE`. Su árbol estaba limpio antes y después. Ningún test suyo cambia con el arreglo |
| OGR FEM2D `32f2a00` (fija `v0.2.24`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla, a la vez que la de Slip2D y la del núcleo (2026-12-09) | 1905 casos: 1904 pasan, 1 fallo, código 1. El fallo es `test_results_recovery_v0015.py::test_faster`, que compara dos cronómetros de su recuperación de tensiones (código suyo, sin el núcleo) y corría en una máquina compartida |
| La misma, **sola** | 1905 de 1905, ninguna fuga, código 0. La cabecera dice `@ b518cc7` y `DEV CORE`; `test_faster` midió 0,277 s frente a 0,372 s. Su árbol estaba limpio antes y después |

`b518cc7` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión y este changelog.
