# OGR Core v0.2.28

**Anisotropic Linear y Snowden modificado leen su superficie de anisotropía en la vertical.**
La estratificación local de un material con superficie de anisotropía era la del segmento de la
polilínea más cercano al punto. Ahora es la del segmento que está en la vertical del punto. Las
juntas del Generalized Anisotropic definidas por superficie siguen leyendo el más cercano. Es un
cambio compatible: ninguna firma cambia y hay dos funciones nuevas. Sí cambian los números que
dan los soportes sobre una superficie plegada.

Lo pidió OGR Slip2D el 2026-12-14, desde su 0.1.568 (D488). La propietaria decidió ese día la
vertical, por defecto y sin opción, y aprobó el plan.

## 0. Lo que se encontró

- **La regla de antes estaba declarada deliberada, y la medida la refuta.** El docstring del
  módulo decía que leer en la vertical «would give the wrong dip everywhere the fold is steep».
  Slip2D evaluó el problema 105 del manual de verificación de la referencia (los dos originales,
  MMO y UMO). Lo hizo sobre la superficie crítica que da la propia referencia, con la puerta del
  validador de su banco. La sonda es `Ejemplos/RS2_Verification Manuals/_auditoria/P11b/d488_lecturas.py`.

  | 105 | Lectura | Bishop | Janbu | Spencer | GLE |
  |---|---|---|---|---|---|
  | MMO | la de antes (más cercano al punto medio de la base) | +1,40 % | +1,63 % | +1,55 % | +0,76 % |
  | MMO | **vertical** | **+0,00 %** | **+0,02 %** | +1,55 % | **+0,07 %** |
  | MMO | el más cercano a la base entera | +1,51 % | +1,40 % | +3,28 % | +1,20 % |
  | UMO | la de antes | +0,82 % | +0,96 % | +2,38 % | +0,75 % |
  | UMO | **vertical** | **+0,54 %** | **+0,63 %** | +1,62 % | **+0,51 %** |
  | UMO | el más cercano a la base entera | +1,53 % | +1,54 % | +3,12 % | +1,71 % |

  Spencer no se acerca con ninguna lectura. Es otra ficha de Slip2D (D489) y queda fuera de esta
  versión.
- **Las juntas del Generalized Anisotropic no cambian**, porque para ellas la ayuda de la
  referencia da la regla: «The point on the anisotropic surface that is closest to the given slice
  base is found, and the angle of the anisotropic surface at that point is taken as the angle of
  anisotropy». Ninguna medida dice otra cosa.
- **Ningún test de Slip2D distingue las dos reglas.** El pedido esperaba que cayeran
  `test_anisotropic_surface_v1126`, `test_snowden_bedding_v1218`, `test_support_bedding_v1231` y
  quizá `test_base_on_contact_v1462`. La suite entera de Slip2D contra este núcleo no tiene ningún
  fallo (sección 3). La razón es que todas las superficies que esos tests llevan a un análisis o a
  un soporte son **un solo segmento recto**, y sobre un segmento recto las dos reglas dan el mismo
  ángulo en cualquier punto. Los pliegues de `test_anisotropic_surface_v1126` solo se leen con
  `closest_segment_index` y `anisotropy_angle_at`, que no cambian. Hoy en Slip2D sobrevive un
  mutante que devuelva `bedding_angle_at` al más cercano. En este repositorio no sobrevive
  (sección 3).
- **El empate en un vértice necesita su tolerancia también en la vertical.** En la x de un vértice
  compartido, el primer segmento da su altura como `a.y + (b.y − a.y)`, y la coma flotante no
  siempre devuelve `b.y`. Por ejemplo, 12,7 + (0,2 − 12,7) = 0,19999999999999930. Desde (10; 0,7),
  las distancias salen 0,5000000000000007 y 0,49999999999999994, y sin tolerancia ganaría el
  segundo segmento un empate que lo es por construcción. Las tolerancias, en x y en y, son
  relativas al tamaño de la polilínea, como en `closest_segment_index`. No he encontrado un caso
  realista en el que una tolerancia absoluta de 1e-9 diera otra respuesta. Con 200 000 pares al
  azar en coordenadas UTM (y entre 4,1 y 4,2·10⁶ m), la suma devolvió siempre `b.y` exacto. Por
  eso ningún test separa las dos formas.

## 1. Qué cambia

`ogr_core/geometry/anisotropic_surface.py`:

- **`vertical_segment_index(polyline, x, y)`**, nueva. Devuelve el segmento cuyo intervalo de x
  contiene `x`, extremos incluidos. Si hay varios (una polilínea que vuelve sobre sí misma en x),
  el de altura más cercana a `y` en esa x. Un segmento vertical solo contiene su propia x, y su
  distancia se mide al intervalo de y que cubre. Si ningún segmento contiene `x`, devuelve lo
  mismo que `closest_segment_index`. Un empate gana el índice menor, así que en un vértice
  compartido manda el segmento dibujado primero. Con menos de dos vértices, `None`.
- **`bedding_angle_on_vertical(polyline, x, y)`**, nueva. Es el ángulo de ese segmento, plegado a
  (−90, 90] como antes, o `None`.
- **`bedding_angle_at(project, material, x, y)`**, lo que leen los soportes
  (`ogr_core/support/bond.py`). Ahora usa `bedding_angle_on_vertical` y sigue la regla de la base
  de la dovela, como pide su docstring desde la v0.1.231 (D228).
- **No cambian** `closest_segment_index`, `anisotropy_angle_at`, `surface_angles_at` ni
  `joint_surface_angles_at`.
- El docstring del módulo explica las dos reglas: para qué materiales es cada una, la medida que
  refuta la frase de antes y la cita de la ayuda que mantiene la de las juntas. La regla del
  vértice queda para las dos.

`ogr_core/geometry/boundary_type.py`: el docstring de `ANISOTROPIC_SURFACE` explica también las
dos reglas.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**:
  1. Subir la fijación a `v0.2.28`, en un commit propio. Desde ese commit los soportes leen la
     vertical sin que el programa cambie nada. Su suite contra este núcleo no tiene ningún fallo
     (sección 3), así que subir la fijación no rompe ningún test.
  2. El rebanador (`ogr_slip2d/slicer.py`, líneas 1884 y 2766 de su 0.1.568) llama a
     `bedding_angle_on_vertical(pl, xc, base_y_mid)` en lugar de `anisotropy_angle_at`. Las dos
     llamadas a `surface_angles_at`, las de las juntas, no cambian. Hay que corregir también el
     comentario de la línea 2759, que dice que la base se lee en el punto más cercano.
  3. Un test contra la referencia: el 105 MMO a ≤ 0,1 % en Bishop, Janbu y GLE, con un mutante que
     vuelva al más cercano y falle (regla 7 de su pedido).
  4. Un test de los soportes sobre un pliegue, que hoy no tiene. Hoy en su suite sobrevive un
     mutante de `bedding_angle_at` que vuelva al más cercano.
  5. Revisar `test_anisotropic_surface_v1126`. Su test
     `test_it_is_the_closest_point_and_not_the_one_overhead`
     fija la regla de antes con `closest_segment_index`. Esa función sigue igual y la usan las
     juntas, así que el test no cae. Lo que dice su docstring («Read vertically it would take the
     shallow one, which is … what this entity exists not to do») ya no es cierto para Anisotropic
     Linear ni para Snowden.
- **OGR FEM2D**: nada. No usa ninguna de estas funciones. Su suite contra este núcleo: sección 3.

## 3. Pruebas

`tests/test_bedding_vertical_v0228.py`, 11 tests:

- **pliegue** (0,0)→(10,0)→(11,10), punto (9,8; 5): la vertical da 0° (segmento 0) y el más
  cercano da 84,29° (segmento 1). Encima del segmento empinado, la vertical da 84,29°;
- **una polilínea que vuelve sobre sí misma en x**, (0,0)→(10,0)→(0,5): en x = 5, el segmento
  cambia con la y del punto. A la misma distancia de los dos, gana el primero;
- **un segmento vertical** solo está en la vertical en su propia x;
- **fuera del alcance horizontal**, en cuatro puntos, el segmento y el ángulo son los de
  `closest_segment_index` y `anisotropy_angle_at`, y no siempre el mismo segmento;
- **un vértice compartido**, leído muy por encima: gana el segmento dibujado primero, e invertir el
  dibujo cambia la respuesta. Lo mismo en pies y con el factor inverso. Un empate que la coma
  flotante rompe (sección 0) se reconoce como empate;
- **`bedding_angle_at`** en un proyecto con un material Anisotropic Linear sigue la vertical;
- **las juntas**: `surface_angles_at` y `joint_surface_angles_at`, en un Generalized Anisotropic
  «Angle or Surface» definido por superficie, siguen dando el ángulo del más cercano en el pliegue;
- con un solo vértice, `None`.

Mutantes, a mano, contra esos 11 tests:

| Mutante | Resultado |
|---|---|
| `bedding_angle_on_vertical` y `vertical_segment_index` devuelven el más cercano | 7 fallan |
| `bedding_angle_at` vuelve a `anisotropy_angle_at` | 1 falla |
| los empates van al último dibujado | 3 fallan |
| sin tolerancia | 1 falla |
| tolerancia absoluta 1e-9 | ninguno falla (sección 0) |

| Qué | Resultado |
|---|---|
| `tests/test_bedding_vertical_v0228.py` | 11 de 11 |
| Suite del núcleo entera, `--jobs 4` (Windows), con la regla (`ccab069`) | 1367 de 1367, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.28 y este changelog | 1367 de 1367, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `ccab069` (regla 8), el 2026-12-14.
La de Slip2D corrió a la vez que la del núcleo; la de FEM2D, sola entre las de este cambio:

| Qué | Resultado |
|---|---|
| OGR Slip2D `518a5bb` (0.1.568, fija `v0.2.27`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla | 8045 casos: 8043 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.28.dev0 … @ ccab069` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `ca90382` (0.0.119, fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla | 2378 de 2378, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.28.dev0 … @ ccab069` (desde un `git worktree` de ese commit) y `DEV CORE`. Su árbol estaba limpio antes y después. Corrió después de la suya, que su sesión tenía en marcha |

`ccab069` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión y este changelog.
