# OGR Core v0.2.25

**Las líneas de corriente ya no dependen de la escala de la velocidad.** El trazador de
`ogr_core.fem.streamlines` sacaba líneas falsas con las velocidades de un suelo real: torcidas, o
cortadas a mitad del modelo. Ahora las líneas de c·v son las de v para cualquier c > 0, como deben.
La API no cambia, y es un cambio compatible.

Lo encontró OGR FEM2D el 2026-12-08, al trazar sus líneas de flujo (su spec 017, T7). Lo reportó
en su `pedido_ogr_core_flujo.md`, sin tocar el núcleo. La propietaria dio el OK al arreglo el
2026-12-09.

## 0. Lo que se encontró

- **El umbral de salida de un triángulo comparaba un tiempo con una longitud.** `_exit` busca dónde
  sale el rayo `point + t·v` del triángulo, y se queda con el lado de menor `t > eps`, con
  `eps = 1e-12 × tamaño` del elemento. Pero `t` es un tiempo (`v` es una velocidad) y `eps` una
  longitud.
  - Al entrar en un elemento, el lado por el que se entró queda a una distancia de redondeo, unos
    1e-16 m. Con |v| ≈ 3e-6 m/s eso es t ≈ 3e-11 s, por encima de `eps`, así que el trazador lo
    tomaba como salida y volvía al elemento del que venía.
  - Con |v| del orden de 1, las dos magnitudes coinciden y el fallo no se ve. Los tests del trazador
    (en OGR Slip2D, `test_streamlines_v1332.py`) usan campos de ese orden.
- **Medido antes del arreglo**, en un rectángulo de 10 × 4 m mallado a 0,5 m con v = (3e-6, 0):
  - la línea que sale de (1, 2) debería ser la recta y = 2, de x = 0 a x = 10. Se apartaba 0,38 m y
    acababa en x = 2;
  - con el mismo campo × 1e-3, × 1 o × 1e3, salía recta;
  - FEM2D, en su malla, midió 1,38 m.
- **OGR Slip2D dibujaba líneas falsas** en su ventana de interpretación. Llama a
  `streamlines(mesh, result.velocity, count=12)` con las velocidades del cálculo, sin normalizarlas.
  - En el campo de su primer ejemplo (107 elementos, |v| máxima 4,7e-6 m/s), 10 de sus 11 líneas
    cambian con el arreglo; una pasa de 50,7 m a 2,2 m de longitud.
  - Las líneas nuevas son, a 1e-6, las que el trazador de antes daba con ese mismo campo × 1e4,
    × 1e5 o × 1e6: las de la escala en que se validó.
  - Sus tests no lo veían, porque comprueban propiedades que las líneas falsas también cumplían:
    cada extremo en el borde o en un sumidero, y que el redondeo no mueve los extremos. Pasan antes
    y después.
- **OGR FEM2D no estaba afectado**: le pasa al trazador las velocidades divididas por la mayor
  (`FlowView._directions`, en su `results/flow.py`).
- **El resto del trazador ya era independiente de la escala.** `_entered` y `_deepest` dan un paso
  de prueba de `1e-7 × tamaño / |v|` a lo largo de `v`, que recorre siempre la misma distancia.
  `_node_outflow` y el deslizamiento por un lado solo miran signos y comparan velocidades entre sí.
  `_exit` era el único sitio.

## 1. Qué cambia

- **`_exit`** compara la distancia recorrida, `t·|v|`, con `eps`. En la práctica: la salida es el
  lado de menor `t` con `t > eps / |v|`. Con velocidad nula devuelve `None`; el trazador ya se
  paraba antes de llamarlo.
- Con velocidades del orden de 1 las líneas apenas cambian: el umbral pasa de `eps` a `eps / |v|`,
  y los lados que se cruzan están mucho más lejos que eso.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada en el código. Al subir la fijación a `v0.2.25`, sus líneas de corriente en
  campos reales pasan a ser las correctas (sección 0). Ninguno de sus tests cambia.
- **OGR FEM2D**: nada le obliga. Al subir la fijación a `v0.2.25` puede quitar la normalización de
  `FlowView._directions`, que su docstring dice que se quita cuando el núcleo lo corrija. Dejarla
  tampoco hace daño: las líneas son las mismas.

## 3. Pruebas

`tests/test_streamlines_scale_v0225.py`, 7 tests. Es el primer archivo de tests del trazador en
este repositorio; los demás siguen en OGR Slip2D. Las referencias son externas (regla 1):

- **Una identidad**: las líneas de c·v son las de v. Se comprueba punto a punto, a 1e-9 m, con
  c = 1e-9, 3e-6, 1 y 1e3, en una malla estructurada (el flujo de punto de estancamiento) y en una
  generada (un campo uniforme oblicuo).
- **El campo uniforme de un suelo real** (3e-6 m/s): el caso de FEM2D sale recto, de x = 0 a
  x = 10, a 1e-9 m. Las líneas de un campo oblicuo también salen rectas, aguas abajo y de borde a
  borde.
- **Un flujo cerrado a la escala de un suelo**: el de punto de estancamiento, con velocidad
  (−2x, 2y) × 1e-6. Su función de corriente es ψ = 2xy, la conjugada armónica de φ = x² − y²
  (Cauchy-Riemann). x·y se conserva a 3e-3 a lo largo de la línea, que va de borde a borde (de
  x = 3 a y = 3).
- **La causa, directamente**: un rayo de 3e-6 m/s que empieza a un redondeo del lado por el que
  entró sale por el lado opuesto, y no por ese.

Con el `streamlines.py` de antes fallan 6 de los 7. El que pasa es el de la velocidad nula, que
no depende del arreglo.

| Qué | Resultado |
|---|---|
| `tests/test_streamlines_scale_v0225.py` | 7 de 7 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el arreglo | 1335 de 1335, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.25 y este changelog | 1335 de 1335, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `87b23a9` (regla 8):

| Qué | Resultado |
|---|---|
| OGR Slip2D `9b07117` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla (2026-12-09) | 7934 casos: 7932 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.25.dev0 … @ 87b23a9` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D, empezada en `5441492` (fija `v0.2.24`), **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla (2026-12-09, terminó a las 06:34) | 1855 casos: 1854 pasan, 1 fallo, ninguna fuga. La cabecera dice `shared: ogr_core 0.2.25.dev0 … @ 87b23a9` y `DEV CORE`. Su sesión hizo dos commits mientras corría (`b697fd0` y `bc7722e`, la spec 018) y dejó cambios sin commit. El único fallo, `test_pending_cases_are_exactly_those_without_a_mesh: 042-columna-no-saturada-gardner`, es el caso 042 que `bc7722e` añadió a mitad de la corrida, y no toca el núcleo. **La propietaria dio la corrida por buena** el 2026-12-09 |

`87b23a9` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión y este changelog.
