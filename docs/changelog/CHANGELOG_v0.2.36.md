# OGR Core v0.2.36

Sin publicar todavía: crece con cada cambio hasta la etiqueta.

## 1. Ninguna institución en el núcleo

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

## 2. Lo que tiene que cambiar cada programa (regla 10)

- **OGR Slip2D**: `tests/test_report_spanish_v1355.py` compara el informe texto a texto. Ya acepta el pie y la empresa
  nuevos cuando el núcleo es la 0.2.36 o posterior.
- **OGR FEM2D** y **OGR GUI**: nada.
