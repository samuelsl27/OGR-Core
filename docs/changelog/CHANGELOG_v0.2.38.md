# OGR Core v0.2.38

**Un pedido de OGR Slip2D (su spec 013, aprobada por la propietaria el 2026-12-28): el apoyo de cada
placa de un ancla helicoidal deja de crecer a partir de dos diámetros de profundidad.**

El formato `.ogr` gana una clave, `plate_bearing`, que solo se escribe cuando el ancla tiene tope. Hay
tres consecuencias que conviene saber:

- **Un archivo guardado no se mueve**: da el mismo número y se guarda igual que estaba.
- **Un ancla nueva nace con el tope**, también la que cree un script sin decir la opción, y su
  resultado cambia.
- **Un programa con un núcleo anterior no abre un `.ogr` que lleve el tope**: falla con un parámetro
  que no conoce.

## 0. Lo que se encontró

- **El apoyo crecía sin límite con la profundidad.** Frente a ensayos de arranque en arena, la suma de
  las placas sin tope sale de media 2.9 veces lo medido en los 18 de Tsuha y Aoki (2010) y 1.9 veces en
  los 13 de Mitsch y Clemence (1985). En 24 ensayos a tamaño real que recoge Perko (2009) sale 2.9 o 1.3
  veces, según se saque φ del SPT con su ec. 3.14 o con su tabla 3.7: ese tercer grupo no fija la cifra.
  En un talud es el lado inseguro: en ocho ejemplos, el factor de seguridad no cambia en tres y baja
  entre un 9 y un 32 % en cinco.
  *Corregido el 2026-12-29, ya etiquetada la versión: decía que los tres grupos salían «entre 1.9 y 2.9
  veces lo medido», y la etiqueta `v0.2.38` conserva esa frase, aquí y en el texto de
  `helical_anchor.py`. No cambia ningún cálculo ni la decisión del tope.*
- **La cita estaba al revés.** El módulo atribuía `sigma'v·Nq` a Perko (2009). Él compara una expresión
  casi igual con 54 ensayos, ve que se pasa y la sustituye por el peso de dos diámetros de suelo
  (pp. 112-114, ec. 4.18). Tampoco es suya la rotura somera en cilindro: describe un cono (pp. 158-161).
- **La ecuación de Perko, tal cual, daría MÁS que antes en placas poco profundas**, porque N'q es mayor
  que Nq: 2.35 veces a dos diámetros y con φ = 35°. Por eso el tope se queda con la menor de las dos.
  Es una decisión del proyecto.
- **El peso efectivo no se puede sacar restando tensiones efectivas.** Con agua solo en la capa de
  abajo, la presión de poros salta en el contacto y la resta sale negativa.
- **Un archivo puede colocar un ancla sin definir ningún tipo.** Entonces calculaba con los valores por
  omisión de la clase, así que cambiar uno le habría cambiado el factor.
- **Queda sin resolver**: no se han encontrado ensayos de anclas que crucen una superficie de rotura.

## 1. Qué cambia

- `ogr_core/support/helical_anchor.py`:
  - `HelicalAnchor.plate_bearing`: `"critical_depth"`, el valor por omisión, u `"overburden"`, la
    fórmula de antes bit a bit. Va en la pestaña «Anchor».
  - `plate_bearing_critical_depth(...)` y `deep_bearing_factor(phi)`, que es N'q; constantes
    `PLATE_BEARING_*` y `CRITICAL_DEPTH_DIAMETERS`.
  - `from_dict` sin la clave da `overburden`; `to_dict` no escribe `overburden`.
  - Un valor desconocido se conserva y se declara con `SupportEvaluationError` al calcular.
  - El texto del módulo dice de dónde sale cada parte y cuáles son decisión del proyecto.
- `ogr_core/support/bond.py`: `effective_unit_weight_above(project, x, y, height, depth,
  pore_pressure)`, el peso efectivo medio del suelo que hay encima de un punto, por capas. Lleva el
  factor de una norma sobre el peso, como `sigma_v_effective_at`.
- `ogr_core/support/support.py`: `SupportType.undeclared()`, el conjunto con el que calcula un soporte
  colocado sin tipo. Solo el ancla helicoidal lo cambia, a `overburden`. `PARAMETER_CHOICES` gana
  `plate_bearing`.
- Tests: `test_helical_critical_depth_v0238.py`, 27 casos, contra cuentas a mano y contra Tsuha y Aoki
  (2010) y Mitsch y Clemence (en Perko, 2009).

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**:
  - `SUPPORT_CHOICES["plate_bearing"]` en `ogr_gui/labels.py`, el nombre del parámetro, su ayuda y el
    español de todo. Propuesta: «Apoyo de las placas», «Con tope a 2 diámetros» y «Con toda la tensión
    vertical».
  - `tests/test_helical_anchor_v1124.py`: `_anchor()` pide `plate_bearing="overburden"`, porque monta
    el modelo publicado. Con esa línea pasan sus 46 casos y no se toca ningún valor esperado.
  - El aviso de su spec (RF-6) en `ogr_slip2d/helical_anchor_notes.py`, una vez por tipo colocado sin
    tope. `test_the_published_model_says_nothing` pasa a esperarlo.
  - La ayuda de `support_type_set` en `ogr_mcp/server.py` nombra la opción y sus dos valores.
  - Su changelog dice que un archivo con tope no se abre en una versión anterior.
- **OGR FEM2D**: nada. No usa este refuerzo.
- **OGR GUI**: nada.

| Dónde | Valor | Inglés |
|---|---|---|
| Parámetro del ancla helicoidal | nuevo | Plate Bearing |

## 3. Pruebas

En Windows, el 2026-12-29, con las suites enteras (regla 8). Los programas midieron `main` en `f39cdc1`
(`0.2.38.dev0`). Lo que se etiqueta tiene el mismo código: después de `f39cdc1` solo cambian el número de
versión, en `pyproject.toml` y `ogr_core/__init__.py`, y este changelog. Hacía falta medir con el número de
desarrollo porque el runner de un programa rechaza una versión publicada que no sea la que fija.

| Qué | Resultado |
|---|---|
| Este repositorio, con el número 0.2.38 (`08327bf`) | 1651 de 1651, código 0, sin fugas |
| OGR Slip2D `b5e44d1e` (su adopción, fija `v0.2.37`), `--jobs 4 --dev-core` | 8637 casos: 8633 pasan, 0 fallos, 4 saltados, sin fugas, código 0 |
| OGR FEM2D `6854364` (0.0.183, fija `v0.2.36`), `--jobs 4 --dev-core` | 2970 casos: 2969 pasan, 1 fallo, de reloj, sin fugas, código 1 |

**OGR Slip2D.** Con su adopción pasan los doce tests que fallaban por esta versión: ocho de
`test_helical_anchor_v1124.py`, por el valor por omisión, y cuatro que piden que el editor ofrezca la opción,
con su nombre y su español. Hasta que esa adopción esté publicada, esos doce salen en rojo en la CI de este
repositorio, que corre el `main` publicado de Slip2D.

De los cuatro saltados, dos piden el banco de validación, que no estaba junto a la copia medida. El del
problema 111 se corrió aparte y pasa: el archivo no trae la opción, y los diez métodos dan el mismo factor bit
a bit que con la v0.2.37. Eso prueba que lo guardado no se mueve; no es una validación, porque el banco no
reproduce el factor publicado de ese problema. Los otros dos son de otro sistema y de otra versión de Python.

**OGR FEM2D.** El fallo es `test_case_005` de `test_gui_interpret_v0015.py`, que pide el primer dibujo en 1.0 s:
1.02 s esta vez. En este PC tarda más con cualquier núcleo: solo, de 1.13 a 1.21 s con la v0.2.36 y de 1.18 a
1.23 s con este código. Es para la sesión de FEM2D.

Es la segunda corrida. La primera coincidió con la suite de OGR Slip2D y el equipo se quedó sin memoria: murió
un tramo con 75 de sus 81 archivos sin terminar, y otros tests fallaron por memoria. En ella falló además
`test_the_default_grace_stops_between_stages`, que cancela un cálculo y espera que pare en 8 s; suelto pasa tres
de tres veces con cada núcleo, y en la segunda corrida también. Cada proceso de FEM2D llega a pedir más de 4 GB.

**La CI.** Con este código pasan, en Linux, la suite de este repositorio con Python 3.11, 3.12 y 3.13 y la de
OGR FEM2D entera, y los conjuntos de procesos en Windows y en macOS (la corrida de la PR 129 sobre `2f4fa2c`).
En las corridas de `main` de las PR 129, 131 y 132 el trabajo de macOS sale cancelado: GitHub no le asignó
máquina en quince minutos.

**La fórmula de antes.** Con `overburden`, las capacidades son idénticas bit a bit a las de la v0.2.36 en 96
anclas, con agua, capas y cohesión.

**Mutantes**, sobre una copia: 15 cambios en la regla, en el peso efectivo y en la lectura y escritura. Los
tests nuevos detectan los 15.
