# OGR Core v0.2.41

**Las condiciones del flujo pueden cambiar con el tiempo dentro de una etapa**: un embalse que baja a una velocidad,
una lluvia dada hora a hora. Es el punto 4 del pedido de OGR FEM2D del 2026-12-17. Además, un nudo deja la cara de
rezume cuando su condición cambia, que era un fallo.

## 0. Lo que se encontró

- **Un embalse que volvía a subir no mojaba la cara de rezume.** En un transitorio por etapas, los nudos retenidos en
  P = 0 pasaban a la etapa siguiente sin mirar si seguían siendo cara de rezume. Si ya tenían otra condición, se
  quedaban a su cota: en un bloque de 4 × 4 m, con el nivel de 1 a 3 m, dos nudos a 1,25 y 1,50 m en vez de 3. La etapa
  salía como convergida. Lo mismo pasaba con un nudo que pasaba a ser impermeable.
- **La lluvia no puede tomar el valor del final del paso**, que es lo que Euler implícito hace con una altura. Con dos
  chubascos en 24 h, la lluvia que entra es el 180 % de la caída con 4 pasos, el 72 % con 10 y el 90 % con 24. Con la
  media del paso es la caída, con cualquier número de pasos.
- **Una altura por debajo de la cota de un nudo es dos cosas distintas.** En el paramento de una presa quiere decir que
  ya no hay agua, y el nudo es cara de rezume. En el borde lateral de un modelo es el nivel freático, y el nudo está en
  succión. Por la altura no se distinguen: tiene que decirlo quien pone la condición.

## 1. Qué cambia

- **`ogr_core.fem.TimeTable`** (nuevo): una tabla de puntos (tiempo, factor), recta entre ellos. `at(t)` da el factor
  en un instante y `mean(t0, t1)`, su media exacta en un intervalo.
- **`SeepageBoundaryConditions.tables`**: las tablas del juego de condiciones, por nombre. Una condición la sigue con
  `table="nombre"` en `add_node` (altura total, altura de presión o caudal) y en `add_segment` (infiltración). El factor
  **multiplica el valor** de la condición.
- **`TransientSeepageSolver.solve_transient`** calcula cada paso con sus condiciones: una altura, con el factor del
  final del paso; un caudal o una infiltración, con la media del paso.
  - `start_time` (nuevo, 0 si no se da) es cuándo empieza la primera etapa. El tiempo de las tablas es el de
    `TransientStage.time`. El estado permanente inicial toma las condiciones de `start_time`.
  - Una etapa con tablas publica `notes["water_in"]`, el volumen de agua que entró por el contorno en la etapa. Coincide
    con `storage_change` salvo la tolerancia de las iteraciones.
- **`reservoir=True`** en una altura total dice que es agua libre sobre el terreno. Un nudo por encima del nivel es cara
  de rezume, y vuelve a tener la altura cuando el nivel sube. También vale en un cálculo permanente.
- **Lo que no se puede seguir se rechaza con su motivo antes de calcular**: una tabla que falta, vacía, con tiempos que
  no crecen o que no cubre las etapas que la usan; una tabla en una condición sin valor o en un cálculo permanente; la
  marca de embalse en algo que no es una altura total. Fuera de la tabla no se supone nada.
  - Sus códigos (`seepage_time.*`) van en un catálogo aparte, `ogr_core.fem.messages.SEEPAGE_TIME_MESSAGES`: el
    programa que no ofrezca las tablas no tiene nada que traducir.
  - `step` no sabe qué hora es: con una tabla da `ValueError`. Se le pasa `bcs.over(t0, t1)`.
- **Sin tablas ni marcas no cambia ningún bit**, ni del cálculo ni del archivo.
- **El fallo de la cara de rezume, corregido**: solo sigue retenido en P = 0 el nudo que sigue siendo cara de rezume.

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR FEM2D**: nada para subir la fijación. Para su spec 048:
  - la función de una condición va como `TimeTable`; la armónica, muestreada en una tabla;
  - llamando una vez por fase, `start_time` es el tiempo final de la fase anterior;
  - la altura del embalse en el paramento lleva `reservoir=True`; la del nivel freático en un borde lateral, no;
  - los mensajes de `SEEPAGE_TIME_MESSAGES`, a su tabla de traducción.
- **OGR Slip2D**: nada. **Cambian los resultados** de un transitorio en el que un nudo de la cara de rezume pasa a tener
  otra condición en una etapa posterior: el embalse que vuelve a subir. Los de antes estaban mal.
  - Si algún día ofrece las tablas, el agua libre que carga el talud (`ponded_water`) lee el valor de la condición sin
    su factor: habría que darle la de cada instante (`bcs.over(t, t)`).

## 3. Pruebas

- **`tests/test_transient_released_face_v0241.py`**, 5 casos. Con el código de antes fallan 4; el otro comprueba que el
  caso tiene cara de rezume.
- **`tests/test_conditions_in_time_v0241.py`**, 34 casos:
  - **Un nivel que baja a velocidad constante** sobre una columna saturada de base impermeable, contra su solución
    analítica, deducida en el test. Con una bajada de 0,5 m, el error es de 5,6 mm con 20 pasos y 0,8 mm con 160: se
    reduce a la mitad al doblar los pasos, que es el orden de Euler implícito.
  - **Una lluvia variable sobre suelo no saturado**, con permeabilidad y humedad exponenciales en la succión, contra su
    solución en serie, también deducida en el test. En cinco instantes de 60 h, el error máximo de la altura de presión
    es de 6,9 cm con 15 pasos por etapa, 3,6 con 30 y 1,8 con 60; la de la superficie va de −0,68 a −1,99 m. La serie se
    comprobó aparte contra diferencias finitas: coinciden a 4·10⁻⁵ en exp(αψ). Chen y otros (2001) publican soluciones
    de este problema, pero solo se ha visto su ficha bibliográfica.
  - **El balance**: el agua que entra es la integral de la lluvia, en el plano y en axisimetría.
  - **Identidades al bit**: una tabla de unos es no tener tabla; un salto dentro de un paso son dos etapas; un embalse
    que baja y sube son las condiciones de cada paso escritas a mano.
  - **La cara de rezume** no tiene presión ni toma agua. **No hay detrás un ensayo publicado de un desembalse a
    velocidad constante en dos dimensiones**: no se ha encontrado ninguno.
- **Los tests distinguen**: el caudal con el valor del final del paso, la altura con la media, la marca de embalse
  ignorada y el reloj desde cero hacen fallar 5, 4, 6 y 2 casos.
- **La suite de este repositorio**, sobre `21a743b` y con `--jobs 4`: 1727 de 1727, sin fugas.
- **La suite entera de OGR Slip2D** (`e5a5e438`, 0.1.641, que fija la v0.2.39; copia limpia, `--jobs 4 --dev-core`)
  contra `21a743b`, en Windows, el 2026-12-30: 8785 casos, 8783 pasan, 0 fallos, 2 saltados (uno es de POSIX y el otro,
  de otra versión de Python), sin fugas.
- **La suite entera de OGR FEM2D** (`d2d8d3d`, 0.0.189, que fija la v0.2.38; copia limpia, `--jobs 8 --dev-core`)
  contra `21a743b`, en Windows, el mismo día: 3056 de 3056, sin fugas.
  - Una corrida anterior no valió: a la copia limpia le faltaba `ogr_fem2d/_engine.pyd`, el motor compilado, que no
    está en git.
