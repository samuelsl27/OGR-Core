# OGR Core v0.2.39

**En curso, sin etiquetar.** De momento solo cambian tests y texto: ningún cálculo.

## 0. Lo que se encontró

- **Dos tests de los trabajos en subproceso fallaban con el equipo cargado.** Salieron el 2026-12-29, con el
  procesador al 100 % por otros programas. Los dos defectos son de los tests; el código hace lo que dice.
  - `test_cancel_kills_the_child_and_everything_it_started` esperaba a que existiera el archivo con el número
    del proceso nieto y lo leía enseguida. Un archivo existe antes de tener contenido: leyéndolo en cuanto
    aparece, sale vacío 434 veces de 5900. `Job.pids()` lee uno igual y ya lo tenía previsto.
  - `test_a_change_of_phase_is_written_inside_the_throttle` exige que no se pierda ninguna fase, pero esperaba
    con `Job.wait`, que lee `progress.json` diez veces por segundo. En Windows, un avance que coincide con una
    lectura se descarta a propósito. Con un padre que lee sin pausa pierden una fase 49 trabajos de 71; sin
    nadie leyendo, 0 de 70.
- **El tercer grupo de ensayos del ancla helicoidal no es firme**: corregido en el texto de
  `helical_anchor.py` y en `CHANGELOG_v0.2.38.md`, sección 0.

## 1. Qué cambia

- `tests/test_api_jobs_v029.py`: `_number_in` espera al número y no al archivo. Escribirlo aparte y renombrarlo
  no servía: en Windows, abrir el archivo justo durante el cambio de nombre da `PermissionError`.
- `tests/test_api_job_progress_v029.py`: ese test espera al proceso sin leer su avance.

## 2. Lo que tiene que cambiar cada programa (regla 10)

Nada.
