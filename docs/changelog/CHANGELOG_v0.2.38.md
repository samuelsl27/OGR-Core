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

- **El apoyo crecía sin límite con la profundidad.** Frente a tres grupos de ensayos de arranque en
  arena, la placa sola sale entre 1.9 y 2.9 veces lo medido. En un talud es el lado inseguro: en ocho
  ejemplos, el factor de seguridad no cambia en tres y baja entre un 9 y un 32 % en cinco.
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

En Windows, el 2026-12-29, contra `5dc1daf` (`0.2.38.dev0`), que lleva todo el código de este cambio. Las
suites, enteras; antes de etiquetar hay que repetirlas contra el núcleo que se etiquete (regla 8).

| Qué | Resultado |
|---|---|
| Este repositorio, `--jobs 4` | 1651 de 1651, código 0, sin fugas |
| OGR Slip2D `458edab1` (fija `v0.2.37`), `--jobs 4 --dev-core` | 8604 casos: 8588 pasan, 13 fallos, 3 saltados, ninguna fuga |
| OGR FEM2D `8dc7871` (0.0.182, fija `v0.2.36`), `--jobs 8 --dev-core` | 2970 casos en dos corridas: queda 1 fallo, de reloj |

**OGR Slip2D.** Doce de los trece son los que esperan a que adopte la opción (apartado 2):

- ocho de `test_helical_anchor_v1124.py`, por el valor por omisión;
- `test_the_core_checks_the_tokens_the_editor_offers`, porque el editor no ofrece la opción;
- `test_every_type_its_rows_help_and_tabs`, `test_every_parameter_its_row_its_key_and_its_help` y
  `test_the_row_label_and_the_key_say_the_same`, porque le faltan el nombre y el español.

El otro, `test_every_action_is_mapped_or_ui_only`, contaba 121 acciones y hay 122, con este núcleo y con
la v0.2.37. Slip2D lo corrigió en `0f57b2c8`, y con ese commit pasa contra este núcleo.

En la CI, que corre el Slip2D publicado (`22f0bc1`, fija `v0.2.36`), salen además los cuatro que ya anuncia
el changelog de la v0.2.37. Salen igual en `main` sin este cambio.

**OGR FEM2D.** La corrida entera coincidió con otra suite de FEM2D y el equipo se quedó sin memoria: un
bloque murió con 14 archivos sin terminar, y fallaron por ello `test_the_blast_in_a_spherical_cavity` y
`test_cancel_stops_it_and_the_window_goes_on`. Esos 16 archivos, repetidos después sin otra suite de FEM2D
a la vez, pasan enteros: 75 de 75. Queda `test_case_005` de `test_gui_interpret_v0015.py`, que pide el
primer dibujo en 1.0 s y en este PC tarda más con cualquier núcleo: solo, tres veces con cada uno, de 1.18
a 1.23 s con este y de 1.13 a 1.21 s con la v0.2.36. Es para la sesión de FEM2D.

**La fórmula de antes.** Con `overburden`, las capacidades son idénticas bit a bit a las de la v0.2.36 en 96
anclas, con agua, capas y cohesión.

**Mutantes**, sobre una copia: 15 cambios en la regla, en el peso efectivo y en la lectura y escritura. Los
tests nuevos detectan los 15.
