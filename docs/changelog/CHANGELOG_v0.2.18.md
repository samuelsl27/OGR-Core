# OGR Core v0.2.18

**Cuatro fichas del paquete P1 del banco de OGR Slip2D: D205, D182, D183 y D235.** Lo pidió la
sesión de Slip2D el 2026-12-03 (Slip2D 0.1.537, núcleo fijado en v0.2.17), con las decisiones de la
propietaria del mismo día. Una rama corta, un commit por ficha.

## 0. Lo que se encontró

- **D205.** `_slice_table` leía `params.get("cohesion", 0)` y `params.get("friction_angle", 0)`:
  con una curva de potencia (problema 44) la tabla imprimía «0» y «0», un material que no existe,
  donde `slice_rows` de Slip2D publica `None`. Y φ salía redondeado al entero (19,6° → «20»).
- **D182.** `AdvancedSettings.from_dict` migraba λ por el valor: un bloque de hoy con ±1,5 volvía
  como 6,0 / −0,1, y uno con ±1,25 (por la cadena) también.
- **D183, el censo que pedía Slip2D**, completo. Un barrido en tiempo de ejecución de todos los
  `dataclass` de `ogr_core` con un campo anotado con una `Enum` da **dos clases más** que el censo de
  Slip2D (`docs/audits/enum_coercion_census_v1192.md`) no tenía: `NodeBC` (que vive ahora en
  `ogr_core.fem.seepage_data`, no en `ogr_fem2d`) y `BlockObjectSpec`. Además, `LineLoad` y
  `DistributedLoad` tienen un tercer campo enumerado, `action`, y el campo de `WaterPressureGrid` es
  `declared_type` (`value_type` es un `InitVar` que ya convertía desde v0.1.202).

  La columna que faltaba, **medida con v0.2.17** el 2026-12-03 (ejecutado; lo que dice «leído» se
  leyó en el código):

  | Clase | Campo(s) | Con una cadena | Arreglo |
  |---|---|---|---|
  | `HydraulicProperties` | `simple_soil_type` | **silencioso**: con el modelo simple, `"clay"` lee el suelo general (`permeability_models.py:188`): kr a 50 kPa 0,3162 en vez de 0,8577; `to_dict` revienta | sí |
  | `WaterPressureGrid` | `declared_type` | **silencioso**: no es el miembro, y la comprobación del análisis (`analysis_runner.py:245` de Slip2D) ve una discrepancia con su método que no existe (leído) | sí, con `None` |
  | `Units` | `failure_direction` | **silencioso**: `"L2R"` no es `LEFT_TO_RIGHT` y el talud se lee de derecha a izquierda (`failure_direction.py:49` de Slip2D) | sí |
  | `Units` | `system`, `time`, `permeability` | `to_dict` revienta (al guardar) | sí, con su clase |
  | `SeismicRecord` | `source_unit` | `to_dict` revienta (al guardar); no entra en ningún cálculo: el registro se guarda en g | **no** |
  | `Distribution` | `dist_type` | **silencioso**: `"uniform"` muestrea la media, 10, cada vez (con el miembro, 7,806 con la semilla 1); `"none"` cuenta como aleatoria; `"lognormal"` no detecta una media negativa | sí |
  | `RandomVariable` | `kind` | **silencioso** en `get_value`/`set_value` (`None`/`False`: la variable no se aplica, leído); `key` y `to_dict` revientan | sí |
  | `Annotation` | `kind` | **silencioso**: `"rectangle"` no es cerrado y su contorno son los dos puntos dados, no los cinco del rectángulo | sí |
  | `FocusObject` | `kind` | **ruidoso**: `KeyError` en `valid` y en `accepts_circle` | **no** |
  | `DxfLayerInfo` | `proposed_kind`, `kind` | **silencioso**: `"ignore"` da una capa reconocida | sí |
  | `NodeBC` (fuera del censo) | `bc_type` | **silencioso**: `"total_head"` no es `TOTAL_HEAD`, `of_type` no lo encuentra y el nodo queda libre en el solver de filtración (`seepage.py:404`) | sí, con el OK de la propietaria |
  | `BlockObjectSpec` (fuera del censo) | `kind`, `left_point`, `right_point` | **silencioso**: una `"polyline"` cae al muestreo de una Line en la búsqueda por bloques (`search.py:6235-6252` de Slip2D, leído); `to_dict` revienta | sí, con el OK de la propietaria |

  El censo de Slip2D tiene ya las otras filas; esta columna la copia Slip2D.
- **D183, los soportes, medidos antes de tocarlos** (lo que pedía la ficha). Ningún camino vive de
  la cadena: `_default_orientation` y `_default_application` devuelven `DEFAULT_*` del registro, que
  son miembros; el lector tolerante de `support.py:337` (`fa.value if hasattr(fa, "value") else
  str(fa)`) es el de `SupportType._force_application`, un atributo del **tipo** de soporte y no de
  `SupportInstance`, y lo escriben solo `coerce_enum` (`ogr_api/ops/supports.py:162`), los
  `DEFAULT_*`, `_apply_extras` (que convierte) y las filas del diálogo (miembros de su combo). Ese
  atributo queda fuera de esta versión, por decisión de la propietaria. Un grep de los tres
  repositorios no encuentra ninguna construcción ni asignación con una cadena de estos campos fuera de
  los argumentos de las operaciones del API, que convierten.
- **D235.** En `local_c_phi`, cualquier τ no finito daba `(1e12, 0)`: un NaN o un −∞ se leía como
  roca. **El censo de Slip2D** (230 modelos del banco con 0.1.537, terminado el 2026-12-04,
  `_auditoria/P1_D235/censo_0.1.537.md` en la raíz del banco): 3 794 587 375 lecturas de
  resistencia, **ningún NaN ni −∞**; las 56 799 +∞ son todas de «Firm soil» del problema 060
  (`infinite_strength`, a propósito). Ningún modelo dio error. Por eso el cambio no mueve ningún
  número del banco.
- **D235, los dos huecos que la ficha mandaba mirar**, medidos:
  - **La tangente analítica** no pasaba por `isfinite`. `max(0.0, nan)` es `0.0` en Python (el
    orden importa: `max(nan, 0.0)` es `nan`; es el asunto abierto 88536 de CPython), así que una
    tangente NaN se leía como tan φ = 0 en silencio, y una +∞ daba `(0, ∞)` (c = τ − σ·∞ = −∞,
    recortado a 0). Las tangentes de los modelos del núcleo no devuelven nunca un valor no finito
    (`_hoek_brown_slope` cae a la secante, la curva de potencia y el hiperbólico se protegen); sí
    podría un modelo externo.
  - **`c_suction`** tampoco se comprueba, pero un NaN ahí no se esconde: `nan or 0.0` es `nan`, y
    llega al factor como NaN. Viene de la presión de poro de la dovela (el rebanador de Slip2D), no
    del modelo de resistencia.
- **D235, los lectores de τ que no pasan por `local_c_phi`** (`ogr_core.support.bond`), leídos y
  sin arreglar, como pedía la ficha:
  - `equivalent_c_phi_at` sí pasa por `local_c_phi`, dentro del `try` de D227: un NaN o −∞ lanza
    ahora el error tipado y el soporte se declara `not_priceable` con la razón del suelo ilegible.
    Hasta v0.2.17 daba `(1e12, 0)`, que ese lector convierte en `(0, 0)` sin decir nada.
  - `soil_shear_strength_at` (la ley del coeficiente de interacción) lee τ del modelo y convierte
    cualquier valor no finito en 0, y `infinite_soil_at` dice que ese material es de resistencia
    infinita: un NaN o −∞ sigue dando una adherencia de 0 atribuida a la roca. Queda como está,
    como pedía la ficha (medirlos, no arreglarlos aquí).

## 1. Qué cambia

### D205 — c y φ de la tabla de dovelas (`176e99e`)

- `ogr_core/report/report_generator.py::_slice_table`: sin valor por defecto en las dos ramas
  (`params.get` y `getattr`); `None` sale «—» por `_fmt`. c y φ con un decimal, como α (la
  propietaria, 2026-12-03, también para c). Docstring con lo que publica cada columna.
- `tests/test_report_slice_c_phi_v0218.py`: Mohr-Coulomb (12,5 / 19,6), curva de potencia («—» /
  «—»), no drenado (40,0 / «—»), un modelo sin `params` y el resto de la fila. 4 de 5 fallan contra
  v0.2.17.

### D182 — la migración de λ por la presencia de claves (`a79e95c`)

- `ogr_core/project/settings.py::AdvancedSettings.from_dict`: sin `tensile_percent`, las cuatro
  reglas en cadena, como antes (también un bloque parcial escrito a mano). Con `tensile_percent`:
  ±1,25 se conserva; 1,5 → 6,0 solo sin `parallel_search` (v0.1.97); −1,5 → −0,1 solo sin
  `max_base_angle_deg` (v0.1.121). El comentario dice las dos ventanas ambiguas que siguen migrando:
  un 1,5 escrito a propósito con 0.1.90–0.1.96 y un −1,5 con 0.1.106–0.1.120.
- `ogr_core/project/design_factors.py`: la nota que citaba D182 como ejemplo de migración, al día.
- `tests/test_lambda_migration_d182_v0218.py`: 17 tests (hoy, cada era, las dos ventanas, el
  bloque parcial de `test_lambda_range_v190.py` de Slip2D, los valores por defecto y D178). 5 fallan
  contra v0.2.17.

### D183 — los campos enumerados guardan el miembro (`d157571`)

- `ogr_core/enum_fields.py` (nuevo): `enum_fields(**campos)`, un decorador de clase que va encima
  de `@dataclass` y pone un `__setattr__` con la regla de `Material.__setattr__` (D154) y la
  conversión del cargador, `read_enum`: un miembro vuelve igual, un valor válido da su miembro y lo
  demás lanza `ValueError` con el código `file.enum_unknown` en la línea que lo escribe, al
  construir y al asignar. `or_none(Enum)` respeta `None`. Rechaza al importar una clase que no es
  dataclass, una congelada o un campo mal escrito.
- Las clases: `LineLoad` (`orientation`, `action`), `DistributedLoad` (`orientation`,
  `distribution`, `action`), `TensionCrackProperties.mode`, `HydraulicProperties` (`model`,
  `simple_soil_type`), `SupportInstance` y `SupportPattern` (`force_application`, `orientation`,
  con `None`), `WaterPressureGrid.declared_type` (con `None`), `Units` (los cuatro),
  `Distribution.dist_type`, `RandomVariable.kind`, `Annotation.kind`, `DxfLayerInfo`
  (`proposed_kind`, `kind`), `NodeBC.bc_type` y `BlockObjectSpec` (`kind`, `left_point`,
  `right_point`).
- Sin cambio: `Boundary` (ruidoso y serializado por nombre), el convenio `str` de
  `ProjectSettings`, `FocusObject` y `SeismicRecord` (ruidosos), `Material` (ya convertía).
- **Por qué no mueve ningún número**: `Enum(miembro)` **es** el miembro, así que quien pasaba
  miembros recibe el mismo objeto; y nadie pasa cadenas (sección 0).
- `tests/test_enum_fields_d183_v0218.py`: 44 tests, por clase: la cadena da el miembro y el mismo
  resultado que el miembro, lo mismo que su `from_dict`, y un valor inválido lanza; más el
  decorador (copias y pickle conservan el miembro). 34 fallan contra v0.2.17.

### D235 — `local_c_phi` y un τ no finito (`ffa96f0`)

- `ogr_core/materials/strength_model.py`:
  - `UnreadableStrengthError(ValueError)`, con `material` (el objeto), `material_name`,
    `model_id` (el `MODEL_ID`, o el nombre de la clase si no tiene), `sigma_n` (la tensión a la
    que se leyó: σ'ₙ, o un paso de la secante), `tau`, `tau_class` (`"nan"` o `"-inf"`), y
    `code`, `values` y `message` (un `Coded`; `str(error)` es su frase inglesa). Viaja por
    pickle (`__reduce__`), porque los trabajos del API vuelven de un subproceso.
  - `local_c_phi`: +∞ sigue en `(1e12, 0.0)` bit a bit, en σ'ₙ y en los pasos de la secante; NaN o
    −∞ en cualquiera de las tres lecturas lanzan el error, también junto a un +∞. Una tangente
    analítica NaN o infinita se deja para la secante, como una que lanza (decisión de la
    propietaria del 2026-12-04, en vez del error que se había propuesto: la secante lee τ, que es
    lo que el modelo dice; la tangente es un atajo). `c_suction`, sin cambio (sección 0).
  - El camino de un τ finito no cambia: la comprobación de `isfinite` ya estaba; lo nuevo es una
    comparación con la tangente. Medido en este PC (sin cronometrar en solitario): 1,04 µs con
    Mohr-Coulomb y 4,12 µs con Hoek-Brown por llamada, antes y después.
- `ogr_core/materials/messages.py`: `UNREADABLE_STRENGTH = "strength.unreadable"` en un catálogo
  nuevo, `STRENGTH_MESSAGES`, con `strength_message()`. El campo `model` es del tipo
  `"strength_model"`, y `tau` agrupa.
- `tests/test_unreadable_strength_d235_v0218.py`: 14 tests con modelos de prueba **sin
  registrar**: +∞ (de `InfiniteStrength` y de cualquier modelo, en σ'ₙ y en un paso), NaN y −∞
  (en σ'ₙ, en cada paso, junto a un +∞ y en el paso de un solo lado), el mensaje, el pickle, la
  tangente (NaN e infinita dan lo mismo que el modelo sin tangente; una finita se usa) y
  Mohr-Coulomb como su recta. 9 fallan contra v0.2.17; los 5 de +∞ y de Mohr-Coulomb pasan en las
  dos, que es lo que no se mueve.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**, en la versión que sube la fijación a `v0.2.18`:
  - **D235, obligatorio**: capturar `UnreadableStrengthError` en los nueve métodos y en Sarma y
    convertirla en una superficie inválida con su razón (`REASON_UNREADABLE_STRENGTH`). Sin la
    captura, una superficie con un τ NaN o −∞ revienta en vez de valer 2,8·10¹⁰. Para traducir el
    mensaje del núcleo, añadir `STRENGTH_MESSAGES` (de `ogr_core.materials.messages`) a las tablas
    de `ogr_gui/core_messages.py`. El valor de `model` es un `MODEL_ID`, que esa tabla traduce con
    `REGISTRY.get(value).DISPLAY_NAME`: con un modelo sin registrar, `get` lanza `KeyError`
    (código `file.strength_model_unknown`), y la guarda de `core_messages._show` lo captura y
    muestra el identificador. La primera respuesta de OGR-Core decía que `get` daba `None`: lo
    corrigió Slip2D. En el núcleo, el único otro sitio que llama a `REGISTRY.get` es
    `StrengthModel.from_dict`, que espera el `KeyError`.
  - Por D205, D182 y D183, nada obligatorio: lo que pedía (el test de D205 contra `slice_rows`, los
    cierres `d182()`, `d183()`, `d205()` y `d235()`) es suyo. Copiar la columna del censo de la
    sección 0 en `docs/audits/enum_coercion_census_v1192.md`.
  - Un soporte sobre un material con un τ NaN o −∞ se declara ahora `not_priceable` por D227
    (sección 0). El banco no tiene ninguno.
- **OGR FEM2D**: nada. D182 y D183 están en su camino, pero no le mueven nada: importa los
  proyectos de Slip2D con `Project.load` (`ogr_fem2d/model/import_slip2d.py`), que ya leía los
  enumerados con `read_enum` y cuyos ajustes de análisis no trae; y donde construye `LineLoad` o
  `DistributedLoad` (un test, `test_model_slip2d_v009.py`) les pasa miembros. No usa la tabla de
  dovelas ni `local_c_phi`. Además fija `v0.2.13`: la v0.2.18 le llega cuando suba su fijación.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Suite del núcleo entera, `--jobs 4` (Windows), con `d157571` | 1171 de 1171, sin fugas |
| Suite del núcleo entera, `--jobs 4` (Windows), con `ffa96f0` | 1185 de 1185, sin fugas |
| Suite del núcleo entera, `--jobs 4` (Windows), con los números en `0.2.18` (el commit de la versión) | 1185 de 1185, sin fugas |

**La regla 8.**

- **OGR Slip2D**, suite entera con `--jobs 4 --dev-core` contra `ffa96f0`, offscreen, corrida por
  su sesión el 2026-12-04: **7858 tests, 7856 pasan, 0 fallan, 2 saltados**, sin fugas ni tramos
  muertos (389 s). El árbol era su `14085fc` (0.1.537) con la parte de D235 puesta, sin commit:
  esa parte no puede entrar en su `main` antes de la etiqueta, porque importa
  `UnreadableStrengthError` y contra la v0.2.17 el programa no arranca. Se publica como su 0.1.538,
  la versión que sube la fijación.
  - La captura va en los diez métodos, con la razón `unreadable_strength` y el código
    `lem.unreadable_strength`. Medido con la lente de la ficha: con NaN y con −∞, los diez dan
    una superficie inválida con esa razón; con `infinite_strength`, Bishop sigue en 2,787·10¹⁰, y
    con Mohr-Coulomb en 1,5511. Un análisis completo con la lente NaN termina sin reventar.
  - Una corrida anterior con el mismo árbol dio 7855 y 1 fallo, que era de Slip2D: su
    `test_every_code_has_a_sample` pedía una muestra para el código nuevo. Se añadió y se repitió
    entera. **Nada de D182, D183 ni D205 hizo fallar un test de Slip2D.**
  - Entre `ffa96f0` y la etiqueta, el código de `ogr_core` no cambia: el commit de la versión
    toca solo los dos números y este changelog.
  - El trabajo «OGR Slip2D against this core» de la CI de la PR (Linux, su `main` publicado,
    `8216709`, sin la parte de D235): 7836 tests, 7829 pasan, **1 falla**, 6 saltados. El que
    falla es `test_gc_guard_v1302.py::TestTheGuard::test_without_it_the_worker_destroys_it`
    (línea 173, `watcher.threads == []`), un test de control de la interfaz Qt de Slip2D: la
    recolección de basura en otro hilo y dónde se destruye un diálogo. **No es de esta versión**:
    falla igual relanzado sobre el mismo commit (run 47294038867) y en una ejecución de control
    sobre `main`, con el núcleo de `0a2a371`, que es el código de la v0.2.17 (run 47298009108:
    los mismos 7829/1/6). La última CI verde de Slip2D aquí era del 2026-11-29, con un `main` de
    Slip2D anterior; su corrida local en Windows lo pasa. Se le pasa a su sesión.
- **OGR FEM2D, a mano no se corre: decisión de la propietaria del 2026-12-04.** Es una excepción
  a la regla 8, con dos razones: los cambios no le mueven nada (sección 2), y su código se está
  cambiando ahora mismo (su spec 008, sin commit). Una corrida contra ese árbol mediría un trabajo
  a medias y chocaría con las corridas de su sesión. Su suite pasa igualmente contra este núcleo
  en el trabajo «OGR FEM2D against this core» de la CI de la PR (Linux, su `main` publicado,
  `5bda541`): **967 de 967**, sin fallos; igual en la ejecución relanzada.
