# OGR Core v0.2.35

**Dos pedidos de OGR Slip2D (sus fichas D515 y D520, decididos por la propietaria el 2026-12-24): un
registro sísmico de paso irregular se remuestrea y se dice, y el constructor de regiones dice qué
extremos de contacto prolonga.**

Es un cambio compatible: ninguna firma pierde nada, el formato `.ogr` no cambia y **las regiones son
las mismas**. OGR Slip2D tiene que traducir los mensajes nuevos (sección 2).

## 0. Lo que se encontró

- **Un registro de paso irregular duraba otra cosa (D515).** `parse_record_text` tomaba el primer
  intervalo para todos: con tiempos 0; 0,01; 0,03; 0,04; 0,07 salían 5 muestras a 0,01 s, 0,04 s en
  vez de 0,07. Solo se comprobaba que creciera el primer intervalo: 0; 0,01; 0,005 se aceptaba.
- **«Solo redondeado» no se puede comprobar con el paso medio.** El pedido daba por redondeado el
  registro cuyos tiempos caen a menos de media unidad de una serie uniforme, con el paso medio. Pero
  el último tiempo también está redondeado: 0; 0,0167; 0,0333; 0,05; 0,0667 se desvía media unidad
  justa, y a 1/60 s con cuatro decimales fallan 131 de 197 longitudes (hasta 0,665 unidades). Lo que
  se comprueba es si **existe** una serie uniforme, y el paso que se da es el medio.
- **Con pocas cifras, redondeado e irregular no se distinguen.** 0; 0,1; 0,3 es también 0,14 s
  redondeado. Por debajo de 10 unidades por paso, los tiempos se toman como están escritos.
- **La última cifra depende de cómo se escribió la columna**: con decimales fijos o con cifras
  significativas (el formato E de los registros), y a veces sin los ceros finales. Se lee de la
  columna entera.
- **La prolongación de un contacto no se decía (D520).** Uno que se queda a 0,6 m de otro lo atraviesa
  y parte la capa de detrás: 4 regiones en vez de 3 en el talud de ejemplo.
- **Y no se detiene en el exterior.** En un modelo cóncavo vuelve a entrar: en un valle, un contacto
  de 10 m en una ladera corta también 100 m² de la de enfrente. No estaba en el pedido. Se dice
  (`reenters`) y no se cambia.
- **`DANGLING_END` era falso**: la región sí se cierra. El saneador lo da también para los extremos
  dibujados más allá del exterior, que se recortan; el texto nuevo vale para los dos.
- **`_extend_dangling_endpoints` era código muerto**: nadie la llamaba en los tres repositorios.

## 1. Qué cambia

- `ogr_core/loads/seismic_record.py`, `parse_record_text`:
  - Todos los intervalos crecen y son finitos, o `TIME_NOT_INCREASING`.
  - Un registro uniforme se lee como antes, bit a bit. Uno solo redondeado es uniforme con el paso
    medio, `(t_final - t_inicial) / (n - 1)`, y no lleva nota.
  - Uno irregular se remuestrea al mayor paso que divide a todos los intervalos, calculado en enteros
    con los decimales escritos, por interpolación lineal. Las muestras del archivo se copian.
  - `MAX_RESAMPLED_SAMPLES = 200_000`: 200 s a 1 ms, unos 4 MB en el `.ogr`. Si harían falta más, el
    registro se rechaza. No limita un archivo que ya es uniforme.
- `ogr_core/loads/messages.py`: `STEP_NOT_CONSTANT` cambia de texto y lleva valores;
  `NO_COMMON_STEP` es nuevo. Las otras cuatro notas siguen siendo frases sin mayúscula ni punto,
  porque completan la del programa («Nothing was imported: …»).
- `ogr_core/geometry/regions.py`: `build_regions(..., extensions=None)` y `EndpointExtension`
  (`boundary`, `end`, `point`, `reaches`, `crosses`, `reenters`). Se anota donde se decide prolongar.
  Fuera `_extend_dangling_endpoints`.
- `ogr_core/project/rules.py`: `contacts_extended(project)`, gemela de `contacts_welded`.
- `ogr_core/geometry/cleanup.py`: `inspect_boundaries` añade `extended_ends`.
- `ogr_core/dxf/messages.py`: el texto de `DANGLING_END`.
- Tests: `test_seismic_irregular_d515_v0235.py` y `test_extended_ends_d520_v0235.py`, 34 casos. Contra
  la v0.2.34 fallan 32; los otros dos fijan que un registro uniforme se lee igual.

Queda fuera, por decisión de la propietaria: detener la prolongación en el primer contacto. Movería
regiones, y quizá factores de seguridad, de modelos ya guardados.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: el español de los textos de abajo, y sus tests que fijan el inglés de antes y la
  lista de códigos (`test_edit_messages_v1434.py`, `test_dxf_messages_v1334.py`,
  `test_model_notes_v1347.py`). Para enseñar los extremos prolongados: `contacts_extended` en
  `project_validate` y en el aviso al dejar de editar, y `extended_ends` en *Limpiar geometría*. El
  texto de ayuda de `dangling_end` en su `dxf_problems_panel.py` dice también que la región no se
  cierra.
- **OGR FEM2D**: nada. No usa el lector de registros, la inspección ni los mensajes del DXF.

| Código | Valores | Inglés |
|---|---|---|
| `seismic.step_not_constant` | `step`, `read`, `made`, `duration` | The time step is not constant: resampled every {step:g} s by linear interpolation ({read} samples read, {made} made, {duration:g} s). |
| `seismic.no_common_step` | `step`, `made`, `limit` | no reasonable common time step: every {step:g} s it would take {made} samples, and the limit is {limit} |
| `dxf.dangling_end` | — | A material boundary end does not reach any other boundary: if it is inside the model, it will be extended in a straight line to the external boundary. |
| `rule.contacts_extended` | `boundary`, `x`, `y`, `reach_x`, `reach_y` | An end of {boundary} is at ({x:.3f}, {y:.3f}), inside the model and on no other boundary: the regions are built with it extended in a straight line to the external boundary, at ({reach_x:.3f}, {reach_y:.3f}). End it on another boundary, or draw it as far as it should go. |
| `rule.contacts_extended_crossing` | los mismos y `crosses` | …, at ({reach_x:.3f}, {reach_y:.3f}), across {crosses}. End it … |
| `rule.contacts_extended_reentering` | los de `contacts_extended` | …, at ({reach_x:.3f}, {reach_y:.3f}), and beyond it, where the line enters the model again. End it … |
| `rule.contacts_extended_both` | los mismos y `crosses` | …, at ({reach_x:.3f}, {reach_y:.3f}), and beyond it, where the line enters the model again, across {crosses}. End it … |

`boundary` es una etiqueta anidada (`rule.boundary_label` o `rule.boundary_label_named`) y `crosses`,
una lista de ellas.

## 3. Pruebas

| Qué | Resultado |
|---|---|
| Regiones de 1500 modelos al azar (taludes y valles, contactos abiertos y lentes), v0.2.34 contra este árbol | 13 238 regiones idénticas, vértice a vértice |
| Extremos anunciados en 600 modelos al azar, contra un muestreo del rayo hecho aparte | 1881 extremos: ninguno de más ni de menos, y los mismos contactos cruzados. En 18 el punto difiere porque el otro extremo del contacto está soldado: el constructor prolonga la línea soldada, y el muestreo, la dibujada |
| Suite entera, `--jobs 8` (Windows), en `0.2.35.dev0` | 1555 de 1555, código 0, sin fugas |
