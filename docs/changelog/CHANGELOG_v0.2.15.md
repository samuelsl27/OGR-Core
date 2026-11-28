# OGR Core v0.2.15

**La tabla de dovelas del informe titula el peso en kN/m (D455 de OGR Slip2D).** Decisión de la
propietaria del 2026-11-28: una sola unidad, kN/m, para toda fuerza por metro de talud que se
enseña o se exporta. Ningún número cambia: solo el rótulo de una columna. Es compatible: ningún
programa tiene que cambiar código.

Lo pidió OGR Slip2D (2026-11-28), después de su 0.1.514, que pasó a kN/m su panel de Interpretar,
y de su 0.1.518 (`c6758bc`), que prepara su test del informe en castellano para las dos cabeceras.

## 0. Lo que se encontró

- **Las fuerzas de las dovelas son por metro de talud.** Lo dice el contrato de `LEMResult`
  (desde Slip2D 0.1.107), y así las escribía ya la tabla de caras de Sarma del informe
  (`_face_table`): PW, E, E′ y X en [kN/m]. La tabla de dovelas, justo encima, titulaba el peso
  «Weight [kN]».
- **El censo de las unidades de fuerza del informe** (`ogr_core/report/`, un solo módulo,
  `report_generator.py`):

  | Dónde | Rótulo | Qué es | Queda |
  |---|---|---|---|
  | `_slice_table`, línea 937 | `Weight\n[kN]` | el peso de la dovela, por metro de talud | **pasa a `[kN/m]`** |
  | `_face_table`, líneas 1079–1080 | `PW`, `E`, `E′`, `X` en `[kN/m]` | fuerzas sobre las caras, por metro | ya en kN/m |
  | tabla de materiales, líneas 888 y 892 | `Unit Weight`, `Sat. Unit Weight` en `[kN/m³]` | peso específico | kN/m³ |
  | tabla de dovelas y de caras | `c`, `σ`, `τ_f`, `u`, `c̄` en `[kPa]` | tensiones | kPa |

  **Ninguna otra fuerza por metro estaba escrita como kN.** `[kN]` solo aparecía en esa cabecera.
  El informe no tabula los soportes, así que la capacidad de un soporte, que es por elemento, no
  sale en él. Tampoco hay momentos (kN·m). Las demás apariciones de «kN» en el módulo son
  comentarios, como el de la línea 600 («25.0 kN/m²», el nombre de una carga). Los nombres de
  carga los compone `ogr_core/naming.py` con su unidad: «Dist {0:.1f} kN/m²» y «Line {0:.1f} kN/m».
- Fuera del informe tampoco hay ninguna fuerza por metro rotulada `[kN]` en `ogr_core`. La «kN»
  sola de `ogr_core/support/helical_anchor.py` («kN per anchor») es por elemento y está bien.

## 1. Qué cambia

- `ogr_core/report/report_generator.py`, `_slice_table`: la cabecera del peso pasa de

  ```
  T("Weight") + "\n[kN]"
  ```

  a

  ```
  T("Weight") + "\n[kN/m]"
  ```

  La traducción no cambia: `T("Weight")` es la misma cadena y la unidad va fuera de ella. Las
  demás columnas, los decimales (el peso, con uno) y los valores, igual.
- `tests/test_report_weight_unit_v0215.py`: 5 tests. La cabecera del peso es `Weight\n[kN/m]`,
  con la columna del factor del peso y sin ella. Es la unidad de las fuerzas de la tabla de caras,
  construida desde una cara. El número que se escribe no cambia, y ninguna columna de la tabla de
  dovelas es una fuerza en `[kN]`. Contra el núcleo de la 0.2.14 fallan 4; el que pasa es el del
  número.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada en su código. Su `tests/test_report_spanish_v1355.py` (desde su 0.1.518)
  ya espera `Weight\n[kN/m]` con un núcleo ≥ 0.2.15, su `.devN` incluida. Cuando suba su fijación
  a `v0.2.15`, puede quitar la rama de `[kN]` de ese test.
- **OGR FEM2D**: nada. No usa el informe.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| `tests/test_report_weight_unit_v0215.py` | 5 de 5; 4 fallan contra el núcleo de la 0.2.14 |
| Suite del núcleo entera, `--jobs 4` (Windows), en `d8e3aa1` | 1077 de 1077, sin fugas, código 0 |

**La regla 8**, el 2026-11-28 en Windows, contra la rama `d455-peso-kn-por-metro`:

| Qué | Resultado |
|---|---|
| OGR Slip2D `c6758bc` (su v0.1.518) entera contra `d8e3aa1` (13:14–13:36) | 7754 casos, 20 fallos en `test_lambda_closure_v1180.py` (11) y `test_lambda_floor_v1184.py` (9). **No vale como evidencia**: arrancó con el D468 de Slip2D sin commit en `ogr_slip2d/slicer.py`, que se fusionó como su 0.1.519 a las 13:35:44, y su sesión lanzó su propia suite a las 13:35:50, con esta aún en marcha. Se repitió |
| OGR Slip2D `43cc959` (su v0.1.519) entera contra `d8e3aa1` (13:47–13:54) | 7754 casos, 21 fallos: los mismos 20 y uno del D468. **No vale como evidencia**: su sesión cambió `slicer.py` y el test del D468 a las 13:47:46 y 13:47:58. Los 20 eran de Slip2D, no de este cambio: caían igual contra la `v0.2.14` fijada (su regla del D468 cortaba las dovelas en el muro del 059), y los arregló en su 0.1.520 (`61f8ed8`). Se repitió |
| OGR Slip2D `3754784` (su cierre de la 0.1.520) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `d8e3aa1` (14:21–14:27), sin otra suite de Slip2D en marcha | 7754 casos: 7752 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. `shared: ogr_core 0.2.15.dev0 … @ d8e3aa1`, `DEV CORE` antes y después. Su árbol, limpio antes y después. `test_report_spanish_v1355.py` espera y lee `Weight\n[kN/m]` |
| OGR FEM2D, en local | No se corrió: su sesión tenía su propia suite en marcha. Cubierta por la CI de Linux, que no usa el informe |
| CI de la PR 60 (Linux), primera corrida | El trabajo de Slip2D, rojo con 1 fallo, el esperado (`test_text_for_text: [('t', 'Weight\n[kN/m]')]`): tomó el `main` de Slip2D de GitHub, `f48df27`, anterior a su 0.1.518. El resto, en verde, OGR FEM2D incluido. Se repitió con Slip2D `3754784` en GitHub |

`d8e3aa1` tiene el mismo `ogr_core` que el commit de la etiqueta: entre ellos solo cambian este
changelog y el número de versión. `docs/consumidores.md` no cambia: la fila de OGR Slip2D se
corrige cuando suba su fijación.
