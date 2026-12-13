# OGR Core v0.2.27

**Un ajuste del proyecto para la resistencia nula de una base en tracción.** `AdvancedSettings`
tiene un campo nuevo, `zero_strength_in_tension: bool = True`. Se guarda en el `.ogr`, en el
bloque `advanced`. El núcleo solo lo guarda: lo aplica cada método de equilibrio límite del
programa. Es un cambio compatible.

Lo pidió OGR Slip2D el 2026-12-13, en su 0.1.560 (D536). La propietaria aprobó el plan ese mismo
día.

## 0. Lo que se encontró

- **Qué es la regla.** Con `True`, la base de una dovela cuya resistencia al corte saldría
  negativa (c + σ′·tanφ < 0, con la base en tracción) se calcula con resistencia nula:
  τ = max(0, c + σ′·tanφ). Mientras c + σ′·tanφ sea positiva, la cohesión se conserva aunque
  σ′ < 0. Con `False` se calcula con esa resistencia negativa, como Slip2D hasta su 0.1.559.
  La referencia de Slip2D aplica la misma regla con una opción activada por defecto. Slip2D sacó
  la regla de los archivos de resultados de la referencia. En su problema 51, Corps of Engineers
  #2 queda a −1,72 % sin la regla y a +0,003 % con ella (su D485). Hoy Slip2D la aplica con un
  interruptor de módulo, `ogr_slip2d.methods.base.ZERO_STRENGTH_IN_TENSION`. El ajuste hace falta
  para poder comparar con un programa que no aplica la regla.
- **El pedido proponía `MethodsSettings`, pero allí rompía los archivos.** `ProjectSettings.from_dict`
  lee los métodos con `MethodsSettings(**data)`, y una clave desconocida lanza `TypeError`. Un
  `.ogr` que llevara `methods.zero_strength_in_tension` no se abriría en un programa que fije un
  núcleo anterior. Medido con el `.venv` de Slip2D, que fija `v0.2.21`: con la clave en `methods`,
  `TypeError: MethodsSettings.__init__() got an unexpected keyword argument`. Con la clave en
  `advanced`, el archivo se abre y la clave se descarta. `AdvancedSettings.from_dict` descarta las
  claves que no conoce. Por eso el campo va en `advanced`, junto a `check_tensile_stresses`. La
  sección no decide la página: el control puede ir en Configuración > Métodos.
- **Sin migración.** Un bloque `advanced` sin la clave (todos los archivos guardados hasta hoy) se
  lee con el valor por defecto, `True`. Al volver a analizar un proyecto antiguo, su factor de
  seguridad cambia si alguna base queda en tracción con resistencia negativa. Eso ya pasaba con
  Slip2D 0.1.560 y su interruptor de módulo. Es la decisión de la propietaria del 2026-12-13.

## 1. Qué cambia

- `ogr_core/project/settings.py`: el campo `AdvancedSettings.zero_strength_in_tension`, con un
  comentario que explica qué es, de dónde sale, que el núcleo no lo aplica y por qué está en
  `advanced`. `to_dict` lo escribe (`asdict`) y `from_dict` lo lee como cualquier otro campo.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**:
  1. Subir la fijación a `v0.2.27`.
  2. Los métodos leen `settings.advanced.zero_strength_in_tension` en lugar del interruptor de
     módulo (`ogr_slip2d.methods.base.ZERO_STRENGTH_IN_TENSION`). Va en **`advanced`**, no en
     `methods` (sección 0). Hace falta un test que demuestre que el ajuste mueve el número (regla
     7). Su escrito da el dato: en el 51, Corps #2 pasa de 1,42216 a 1,39766.
  3. El control va en Configuración > Métodos, con su `tr()` y en el menú (reglas 2 y 3).

  Su suite, sin cambios en su código, contra este núcleo: sección 3.
- **OGR FEM2D**: nada. No lee el campo. Su suite contra este núcleo: sección 3.

## 3. Pruebas

`tests/test_zero_strength_in_tension_v0227.py`, 6 tests:

- el valor por defecto es `True`;
- un bloque sin la clave, y uno vacío, se leen como `True`;
- `True` y `False` sobreviven a `asdict` y `from_dict` en `AdvancedSettings`, y a `to_dict` y
  `from_dict` en un `ProjectSettings` entero, donde la clave va en `advanced` y no en `methods`;
- un bloque guardado antes de esta versión conserva los demás valores que llevaba;
- `MethodsSettings` sigue rechazando una clave que no conoce. Si dejara de hacerlo, la razón
  apuntada junto al campo ya no valdría.

Que el ajuste mueve el número lo comprueba Slip2D, que es quien lo aplica (regla 7).

| Qué | Resultado |
|---|---|
| `tests/test_zero_strength_in_tension_v0227.py` | 6 de 6 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el campo (`674cd58`) | 1356 de 1356, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.27 y este changelog | 1356 de 1356, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `674cd58` (regla 8), a la vez
que la suite del núcleo y que la de otro programa de la máquina (2026-12-13):

| Qué | Resultado |
|---|---|
| OGR Slip2D `a243f9e` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla | 8004 casos: 8002 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.27.dev0 … @ 674cd58` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `a43014c` (fija `v0.2.26`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla | 2154 de 2154, ninguna fuga, código 0. La cabecera dice `@ 674cd58` y `DEV CORE`. Su árbol llevaba 6 líneas sin commit de su sesión, en `ogr_fem2d/engine/reference/` (Duncan-Chang, ajeno a los ajustes del proyecto), las mismas antes y después de la corrida. No se pudo medir sobre una copia limpia de su `HEAD`: copiar su motor compilado desde su carpeta queda fuera de lo que esta sesión puede hacer |

`674cd58` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión y este changelog.
