# OGR Core v0.2.36

**Un pedido de OGR Slip2D (su ficha D526, decidida por la propietaria el 2026-12-25): un contorno que
se toca o vuelve sobre sí mismo se ve, se dice dónde y se rechaza como el que se cruza; y el
constructor de regiones ya no falla con él.**

**Y ninguna institución en el núcleo** (sección 2, indicación de la propietaria del 2026-12-25).

El primero es un cambio compatible: ninguna firma pierde nada, el formato `.ogr` no cambia y un archivo guardado
con un contorno así se abre. OGR Slip2D tiene que traducir un texto nuevo (sección 3).

## 0. Lo que se encontró

- **Solo se veía el cruce limpio.** Un exterior (0,0) (40,0) (25,0) (15,10) (0,10) entraba sin aviso y
  dio un factor de seguridad de 1,2275 para un terreno de 25 m que quien lo dibujó creía de 40. Se
  escapaban la espina, el vértice sobre un lado ajeno, el vértice repetido y los lados solapados.
- **Los tres últimos hacían fallar las regiones** con `'MultiPolygon' object has no attribute
  'exterior'`. También algunos cruces, que el pedido no traía: (0,0) (10,0) (10,10) (4,-2) (0,10).
- **Una espina cabe en tres vértices** de una línea abierta, y `polyline_refusal` no miraba por debajo
  de cuatro.
- **Una lente que se toca en un punto se calculaba bien.** Se rechaza igual (decisión de la
  propietaria, 2026-12-26): dos lentes que comparten el vértice dan las mismas regiones. Una guardada
  sigue dando las suyas.
- **Una línea abierta que vuelve a su primer punto** también se toca. Como contacto se prolongaba por
  los dos extremos y daba una región de más.

Queda sin tocar, y es anterior a esta versión: el exterior (0,0) (10,10) (10,0) (0,10), que se cruza en
su centro, da **una** región de 25 m² de las dos que dibuja, porque la reparación del anillo pierde la
otra. No puede entrar por ninguna puerta que pregunte la regla, pero un archivo guardado sí lo trae.

## 1. Qué cambia en los contornos

- `ogr_core/geometry/cleanup.py`:
  - `self_contact(polyline, tol=None)` devuelve `None` o un `SelfContact(kind, point)`, con `kind`
    `"touches"` o `"crosses"`. El punto es la punta de la espina, el vértice que toca o el cruce.
  - `has_self_intersections(polyline, tol=None)` es si `self_contact` encuentra algo. El cálculo del
    cruce es el de antes: lo que se rechazaba se rechaza.
  - Dos vértices **consecutivos** iguales son un duplicado y no un contacto; en un anillo lo son el
    último y el primero.
  - La tolerancia sale del propio contorno (`closing_tolerance`, 1e-6 de su diagonal) y no del modelo:
    así la puerta que lo añade y la inspección del modelo responden lo mismo.
  - `inspect_boundaries`: `self_intersects` vale también para lo que se toca, y cada fila lleva
    `self_contact` y `self_contact_at`.
- `ogr_core/project/rules.py`: `Refusal` gana `point`, `(x, y)` o `None`. `polyline_refusal` rechaza el
  contorno que se toca, de cualquier tipo y número de vértices, y con ella `boundary_refusal` y
  `conversion_refusal`. El código es el mismo, `self_intersecting`; la frase, `SELF_TOUCHING`.
- `ogr_core/geometry/regions.py`: un exterior que al repararlo queda en varios polígonos da `[]`, como
  uno sin área. No da sus trozos porque cuál de ellos es el terreno no lo sabe el constructor, y en la
  importación de un DXF las áreas cuadrarían y no saldría ningún aviso.
- `Project.load` no cambia: no miraba esto y sigue sin mirarlo. Lo fija un test.
- Tests: `test_self_contact_d526_v0236.py`, 39 casos. Contra la v0.2.35 fallan 35; los otros cuatro
  fijan lo que no cambia.

Queda fuera, por decisión de la propietaria (2026-12-26): el final «review … and accept it» de dos
rechazos de resistencias antiguas. Los tests de OGR Slip2D fijan esas frases, así que él las acepta
antes; las nuevas están en `docs/consumidores.md`.

## 2. Ninguna institución en el núcleo

La Universidad Politécnica de Cartagena figuraba como institución del programa, y no lo es:
la universidad es solo donde se hace el doctorado y no tiene otra vinculación con la suite (indicación de la propietaria del 2026-12-25).

- **`ProjectSummary.company` nace vacío.** Nacía con «UPCT»: todo proyecto nuevo de cualquier usuario decía en su resumen
  y en su informe que la empresa era la universidad. Un `.ogr` guardado conserva lo que lleve escrito; uno sin ese
  campo se lee ahora vacío. El informe escribe «—» en un campo vacío, como ya hacía.
- **El pie del informe PDF** nombra solo al autor.
- `ogr_core.__institution__` desaparece. Nadie lo leía en los repositorios de la suite.
- La cabecera de copyright de cada archivo, `LICENSE` (solo el aviso del final), `CLA.md`, `CONTRIBUTORS.md` y los README
  nombran solo al autor.
- Tests: `test_no_institution_v0236.py`.

## 3. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**:
  - El español de `SELF_TOUCHING`. Hasta entonces la ventana lo enseña en inglés.
  - Enseñar el punto: `Refusal.point` en los rechazos y `self_contact_at` en *Limpiar geometría*.
  - `_make_boundary` (`ogr_api/ops/model.py`) y `status_of` (`ogr_api/ops/project.py`) preguntan a mano
    `len(vertices) >= 4 and has_self_intersections(...)` y dicen «crosses itself»: se saltan la espina
    de tres vértices y dicen que se cruza lo que solo se toca. `self_contact` da las dos cosas.
  - El aviso al abrir un archivo y el de después de importar un DXF.
  - Por la sección 2, nada más: `tests/test_report_spanish_v1355.py` compara el informe texto a texto. Ya acepta el pie y la empresa
    nuevos cuando el núcleo es la 0.2.36 o posterior.
- **OGR FEM2D**: nada. Un `.ogr` cuyo exterior no da regiones ya lo rechaza al importarlo, con su
  mensaje; antes le llegaba el `AttributeError`.
- **OGR GUI**: nada.

| Dónde | Valor | Inglés |
|---|---|---|
| `Refusal.code` `self_intersecting`, `rules.SELF_INTERSECTING` | sin cambios | The edit makes the boundary cross itself. |
| `Refusal.code` `self_intersecting`, `rules.SELF_TOUCHING` | nuevo | The edit makes the boundary touch itself or fold back on itself. |

## 4. Pruebas

| Qué | Resultado |
|---|---|
| Los `.ogr` de la suite en el PC de la propietaria, con la v0.2.35 y con este árbol | 38 702 archivos, 890 contornos distintos: ningún aviso con ninguna de las dos |
| Regiones de los modelos distintos de esos archivos y de 750 al azar (taludes, contactos abiertos y lentes) | 1117 modelos, 4690 regiones idénticas, vértice a vértice |
| Los mismos contornos en metros, en milímetros, en UTM, en UTM y milímetros, y a 1 cm en UTM | La misma respuesta y el mismo punto en los cinco |
| Tiempo con 5000 vértices | 8,4 s, de ellos 7,8 s del cruce de antes |
| Suite entera, `--jobs 8` (Windows), en `0.2.36.dev0` y otra vez con el número 0.2.36 y este changelog | 1597 de 1597 las dos veces, código 0, sin fugas |

Los programas, en Windows, enteros, con `--jobs 4 --dev-core` (regla 8), contra `2cbf395`, que lleva
los dos cambios (2026-12-27). El código es el de esta versión, salvo el número. Ninguna otra suite del
mismo programa corrió a la vez:

| Qué | Resultado |
|---|---|
| OGR Slip2D `d804b87` (0.1.621, fija `v0.2.35`) | 8417 casos: 8415 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0 |
| OGR FEM2D `1d44367` (0.0.180, fija `v0.2.26`) | 2969 casos: 2969 pasan, ninguna fuga, código 0 |

`test_gui_interpret_v0015.py::TestD15::test_case_005` de FEM2D, el cronómetro con tope de 1,0 s que ya
salió en la v0.2.33, la v0.2.34 y la v0.2.35, esta vez pasa. El día antes, con otro programa ocupando
unos 13 núcleos, falló igual con el `v0.2.26` que FEM2D fija (1,07 a 1,15 s) y con este núcleo (1,14 a
1,21 s).
