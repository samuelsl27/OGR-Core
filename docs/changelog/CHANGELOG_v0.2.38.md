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

PENDIENTE
