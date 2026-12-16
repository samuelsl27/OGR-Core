# OGR Core v0.2.29

**La función entre dovelas definida por puntos: `MethodsSettings.interslice_points`.** Es un campo
nuevo con pares `[x, f]` y `None` por defecto. Solo lo lee GLE cuando
`interslice_function == "points"`. El núcleo solo lo guarda. Es un cambio compatible: ninguna firma
cambia, un proyecto sin puntos se guarda igual que antes y un archivo de antes se abre igual.

Lo pidió OGR Slip2D el 2026-12-16 (D481).

> **Aviso: un `.ogr` guardado con puntos no se abre con un programa que fije la v0.2.28 o una
> anterior.** `MethodsSettings` rechaza una clave que no conoce (`TypeError`), y esta versión no
> lo cambia. Un archivo sin puntos no lleva la clave y se abre con cualquier versión.

## 0. Lo que se encontró

- **Los dos últimos campos nuevos de este tipo no fueron a `methods`, justo por esa razón.** Los
  ajustes de Sarma (v0.1.464, D357) tienen su propia sección, y `zero_strength_in_tension`
  (v0.2.27, D536) está en `advanced`, cuyo `from_dict` descarta las claves desconocidas. Así un
  archivo nuevo se abre en un programa viejo. Este campo va en `methods`, como lo pide Slip2D y
  junto a la función que lo lee, y acepta la incompatibilidad. En otra sección, un Slip2D viejo
  abriría el archivo y perdería los puntos sin decir nada. Con `interslice_function == "points"`,
  que su motor no conoce, el archivo no le serviría de todos modos. El comentario junto al campo
  lo explica. `test_methods_settings_still_refuses_an_unknown_key` fija que `methods` sigue
  rechazando una clave desconocida, también con el `from_dict` nuevo.

## 1. Qué cambia

`ogr_core/project/settings.py`:

- **`MethodsSettings.interslice_points: Optional[list[list[float]]] = None`**, nuevo. El núcleo no
  valida los puntos. Lo hace el motor de Slip2D
  (`ogr_slip2d.methods.gle.interslice_points_problem`): al menos dos, finitos, x estrictamente
  creciente de 0 a 1.
- **`MethodsSettings.from_dict`**, nuevo. `ProjectSettings.from_dict` lo usa en lugar de
  `MethodsSettings(**data)`. Lee `interslice_points` como lista de listas de `float`, sin tuplas
  ni enteros, para que un proyecto guardado y abierto sea igual al que se guardó. Un valor que no
  sea una lista de pares de números se queda como está: rechazarlo es cosa del motor, y un archivo
  no debe dejar de abrirse por eso. Una clave desconocida sigue lanzando `TypeError`.
- **`ProjectSettings.to_dict`** escribe la clave solo si no es `None`, como `sarma` desde la
  v0.1.464 (D357). Así ni el archivo ni la huella de un proyecto sin puntos cambian. Una lista
  vacía sí se escribe, porque es un valor.
- El comentario de **`interslice_function`** dice ahora que los ids salen de
  `ogr_slip2d.methods.gle.INTERSLICE_IDS`: las cuatro formas con nombre más `points`.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: subir la fijación a `v0.2.29`, en un commit propio, antes de los cambios de D481
  que leen o escriben `interslice_points`. Con una fijación anterior, `settings.methods` no tiene
  el campo y un archivo con puntos no se abre. El test de la regla 7, el que demuestra que los
  puntos mueven el factor de seguridad, es suyo: el núcleo solo los guarda.
- **OGR FEM2D**: nada. No usa `MethodsSettings`.

## 3. Pruebas

`tests/test_interslice_points_v0229.py`, 10 tests:

- el valor por defecto es `None`;
- un proyecto sin puntos no lleva la clave en `methods` ni en el archivo, aunque
  `interslice_function` sea `points`. Los demás campos de `methods` se escriben como antes;
- los puntos vuelven idénticos por `ProjectSettings` y al guardar y abrir un `.ogr`
  (`back.settings == p.settings`);
- tuplas y enteros vuelven como listas de `float`;
- una lista vacía se escribe y vuelve;
- un valor que el motor rechazaría (no es una lista, un par con texto o `None`, un número suelto)
  se abre tal cual;
- los demás campos de `methods` se leen igual, y `from_dict({})` da el valor por defecto;
- `MethodsSettings` sigue rechazando una clave desconocida, con `from_dict` y sin él.

Mutantes, a mano, contra esos 10 tests:

| Mutante | Resultado |
|---|---|
| `to_dict` escribe siempre la clave | 2 fallan |
| `from_dict` no convierte a `float` | 1 falla |
| `ProjectSettings.from_dict` vuelve a `MethodsSettings(**data)` | 1 falla |
| `MethodsSettings.from_dict` descarta las claves desconocidas | 1 falla |

| Qué | Resultado |
|---|---|
| `tests/test_interslice_points_v0229.py` | 10 de 10 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el cambio | 1377 de 1377, código 0 |

Los programas, con su comando de publicar y `--dev-core`, contra `349aa95` (regla 8), el 2026-12-16:

| Qué | Resultado |
|---|---|
| OGR Slip2D `29f6119` (0.1.570, fija `v0.2.28`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, **con los cambios de D481 sin commit en su árbol** | 8058 casos: 8056 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.29.dev0 … @ 349aa95` y `DEV CORE`. Su test de D481, `test_gle_points_function_v1571.py`, que guarda los puntos en `interslice_points`, corrió y pasa. Su árbol (estado y diff) era el mismo antes y después |
| OGR FEM2D | **pendiente**: su sesión estaba corriendo su propia suite |

`349aa95` tiene el `ogr_core` de esta versión.
