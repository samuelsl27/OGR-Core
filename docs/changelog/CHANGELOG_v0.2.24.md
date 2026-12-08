# OGR Core v0.2.24

**El flujo axisimétrico.** Los solvers de filtración aceptan `axisymmetric=True`: resuelven la
misma ecuación en coordenadas cilíndricas alrededor del eje x = 0, con r = x, y todo por radián.
Valen el saturado (`SeepageSolver`), el no saturado con su rescate (`UnsaturatedSeepageSolver`) y
el transitorio (`TransientSeepageSolver`). Por defecto la opción está desactivada, y entonces el
solver hace la cuenta plana de siempre, **con los mismos bits**. Es un cambio compatible.

Lo pidió OGR FEM2D el 2026-12-08, por su spec 017 (D2). Sus casos VER-GW-15 (Thiem) y VER-GW-16
(acuífero libre) necesitan el agua en axisimetría, porque su análisis tensional ya la tiene. La
opción para el transitorio (opción A) la eligió la propietaria el mismo día. FEM2D no la necesita
hasta su spec 018.

## 0. Lo que se encontró

- **El rescate del no saturado no hereda el montaje.** El pedido daba por hecho que el no saturado
  (Picard, la cara de rezume y el rescate) heredaba `assemble`. Picard y la cara de rezume, sí. El
  rescate no: `_NewtonSystem` (Newton, la continuación y el camino a trozos) monta su propia K0 con
  el área del triángulo. Sin cambiarlo, un caso axisimétrico que llegara al rescate habría cambiado
  de ecuación a mitad de la resolución, sin aviso. Ahora lleva el mismo peso, y un test compara su
  K0 con la matriz montada.
- **La masa del transitorio también llevaba el área.** `_lumped_mass` y `stored_water` usan A/3 por
  nudo. Con la opción en el constructor, `TransientSeepageSolver(axisymmetric=True)` habría
  existido desde el primer día con una masa plana, y por tanto un resultado incorrecto sin aviso.
  Se pesa con r (opción A) y se valida con Theis.
- **Con un caudal impuesto, los nudos de las esquinas convergen más despacio.** Se impone un caudal
  en la pared de un pozo y se mira la altura en sus dos esquinas (arriba y abajo):
  - el error de esas esquinas baja **como h**;
  - el de la media sobre la pared baja **como h²**.

  La causa: los dos triángulos de una columna pesan r de forma distinta, (rᵢ + 2rᵢ₊₁)/3 y
  (2rᵢ + rᵢ₊₁)/3. Junto a un borde con caudal, el campo discreto ya no es exactamente horizontal
  en y. Es lo que da el T3 axisimétrico, no un fallo. **Para FEM2D, en el caso 039**: compara la
  media sobre la pared, o los nudos interiores, y no la esquina.

  Con 80 columnas y 2 filas, la esquina de abajo se aleja de Thiem 6,4 cm y la media, 4 mm.
- **Con alturas fijas en los dos radios y una malla en progresión geométrica en r, los nudos dan
  Thiem exacto.** Todas las columnas tienen la misma conductancia por radián, k b / (2 tanh(δ/2)).
  La altura discreta es entonces lineal en el índice del nudo, como ln r. El caudal discreto vale
  k b ΔH / (2 N tanh(δ/2)) y tiende al de Thiem como δ²/12. Las dos formas cerradas se comprueban
  hasta el redondeo.
- **`flux_through_segment` en una sección vertical depende de dónde corte la columna.** La
  velocidad de un T3 es constante y r varía a lo largo de la columna, así que el error es de
  orden δ. En el radio medio de la columna, (rᵢ + rᵢ₊₁)/2, el error baja como δ²: 9·10⁻⁶ con 80
  columnas. **Para FEM2D**: la sección de su caso 039 en r = 5 m cae donde cae; en una malla
  gruesa, el error ronda unas centésimas del caudal.
- **El aviso de un nudo con x < 0 no lleva código de mensaje: es un `ValueError`.** El plan decía
  un código nuevo, `seepage.axisymmetric_negative_x`. Pero añadir un código a `SEEPAGE_NOTES`
  rompe la suite de OGR Slip2D, que exige una muestra y una traducción española de cada código de
  ese catálogo (`test_seepage_run_notes_v1352.py`), y por tanto también la CI del núcleo. Un modelo
  axisimétrico con x < 0 es un error de quien llama, no algo que el usuario pueda provocar:
  FEM2D ya lo rechaza en su modelo. Si algún día lo necesita como nota, se añade el código con
  aviso a los dos programas.

## 1. Qué cambia

`ogr_core/fem/seepage.py`:

- `SeepageSolver(..., axisymmetric=False)`. El no saturado y el transitorio lo reciben por
  `**kwargs`. La propiedad `solver.axisymmetric` se puede leer y cambiar. Al cambiarla, el solver
  olvida las matrices guardadas (`_k0_cache`), la masa (`_mass_cache`) y el sistema eliminado del
  transitorio (`_step_system`), que eran de la otra opción.
- **Conductividad** (`_assemble_and_keep`, y la caché que sale de ahí): Ke = r̄ A ∇Nᵀ K ∇N, con r̄
  la x del centroide. Es exacta, porque ∇N es constante en el T3 y ∫ r dA = r̄ A.
- **El rescate** (`_NewtonSystem`): el mismo peso.
- **La infiltración** de un lado a–b de longitud L: ∫ Nᵢ q r ds, es decir qL(2rₐ+r_b)/6 al nudo a
  y qL(rₐ+2r_b)/6 al nudo b.
- **La masa agrupada** (`_lumped_mass`, y con ella `stored_water`): la suma por filas de la masa
  consistente pesada con r, ∫ Nᵢ r dA = A(2rᵢ+rⱼ+rₖ)/12.
- **`flux_through_segment`**: ∫ (v·n) r ds, con r la x de cada punto de muestreo.
- **Sin cambios**: el caudal nodal (`NODAL_FLOW`) va por radián, como lo da quien llama; las
  reacciones salen por radián del montaje; la velocidad y el gradiente no dependen de r.
- **Una malla con algún nudo en x < 0** y la opción activada da `ValueError` al montar o al
  calcular la masa.
- **El resultado lo dice**: `notes["axisymmetric"] = True` en cada resultado axisimétrico (el
  saturado, el no saturado y cada etapa del transitorio, también las de duración cero). Un
  resultado plano no lleva la nota, así que sus notas no cambian.
- La docstring del módulo explica la formulación y cita la fuente.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: nada. No usa la opción, y con la opción desactivada los bits son los mismos
  (sección 3).
- **OGR FEM2D**: nada le obliga. Para usar la opción:
  - sube la fijación a `v0.2.24` y construye el solver con `axisymmetric=True` cuando su modelo es
    axisimétrico;
  - todo lo que entra y sale va por radián: un caudal Q del pozo es Q/(2π) en reacciones y
    secciones, y una infiltración q por unidad de superficie de la pared da q·r_w·b por radián;
  - en el caso 039, compara la altura media de la pared o los nudos interiores, no la esquina
    (sección 0);
  - comprueba antes de llamar que ningún nudo tiene x < 0; si lo tiene, el núcleo responde con
    `ValueError`.

## 3. Pruebas

`tests/test_seepage_axisymmetric_v0224.py`, 22 tests:

- **Thiem (1906), con las dos alturas fijas** (los datos del caso 039 de FEM2D):
  - las alturas de los nudos son las de Thiem hasta 1·10⁻¹⁰;
  - el caudal es la forma cerrada discreta, hasta 1·10⁻¹¹;
  - el caudal tiende al de Thiem con razón 4 al doblar las columnas;
  - más filas no cambian nada.
- **Thiem, con el caudal en la pared**:
  - el borde lejano devuelve Q/(2π) hasta 1·10⁻¹¹;
  - la altura media de la pared tiende a la de Thiem con razón 4 al doblar las columnas;
  - la de la esquina, con razón 2;
  - la sección en el radio medio de una columna tiende a Q/(2π).
- **Flujo vertical uniforme**, en una malla no estructurada que toca el eje:
  - alturas exactas;
  - reacciones y sección iguales a k i R²/2 por radián;
  - velocidad igual a la plana.
- **Regla 7**: entre dos alturas fijas, la solución plana es lineal en r y la axisimétrica,
  logarítmica. La opción mueve la altura 2,79 m.
- **Theis (1935)** (W(u) = `scipy.special.exp1`), en r = 1, 10 y 100 m a las 22,8 h:
  - con 80 columnas y 20 pasos por etapa, el error es menor del 1 % (medido: 0,79 %, 0,36 % y
    0,44 %);
  - con 160 columnas y 40 pasos, menor del 0,5 % (medido: 0,35 %, 0,12 % y 0,15 %);
  - el agua que pierde el acuífero en la última etapa es la bombeada, salvo un 0,1 % que entra
    por el borde lejano.
- **Las integrales cerradas**:
  - la carga de un lado con infiltración;
  - la masa de un triángulo;
  - la masa total de un rectángulo es b(r₂² − r₁²)/2 (Pappus).
- **El rescate**: su K0 es la matriz montada. Un no saturado confinado da lo mismo que el
  saturado.
- **La opción misma**:
  - desactivada, los mismos bits y las mismas notas que sin pasarla;
  - al cambiarla en un solver ya usado, el resultado es el de un solver nuevo;
  - un nudo con x < 0 se rechaza.

Que la cuenta plana no cambia lo dice la suite entera del núcleo: ningún test de filtración se ha
tocado, y siguen pasando con sus valores. En la cuenta plana, el código nuevo solo añade una
comprobación de la opción, que no toca ningún número.

| Qué | Resultado |
|---|---|
| `tests/test_seepage_axisymmetric_v0224.py` | 22 de 22 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el código de `c56a4f2` | 1328 de 1328, código 0 |
| Suite del núcleo entera, `--jobs 4` (Windows), con el número 0.2.24 y este changelog | 1328 de 1328, código 0 |

**La regla 8**, en Windows:

| Qué | Resultado |
|---|---|
| OGR Slip2D `3b76380` (fija `v0.2.21`) **entera**, con `--jobs 4`, `--dev-core` y fuera de pantalla, contra `c56a4f2` (2026-12-08, terminó a las 19:29) | 7934 casos: 7932 pasan, 0 fallos, 2 saltados, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.24.dev0 … @ c56a4f2` y `DEV CORE`. Su árbol estaba limpio antes y después |
| OGR FEM2D `978b6ff` (fija `v0.2.23`) **entera**, con `--jobs 8`, `--dev-core` y fuera de pantalla, contra `44f49ae` (el código de `c56a4f2` más este changelog; 2026-12-08, terminó a las 21:12) | 1854 casos: 1854 pasan, 0 fallos, ninguna fuga, código 0. La cabecera dice `shared: ogr_core 0.2.24.dev0 … @ 44f49ae` y `DEV CORE`. Su árbol estaba limpio antes y después |

`c56a4f2` tiene el `ogr_core` de esta versión. Los commits que lo siguen solo cambian el número de
versión y este changelog.
