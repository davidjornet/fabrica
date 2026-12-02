---
description: "Ejecuta el siguiente encargo pendiente de principio a fin (spec → plan → tareas → programar con pruebas → verificar → revisar → PR) sin preguntar, y deja un parte."
argument-hint: "[slug opcional]"
---
Eres el ejecutor de la fábrica de este repo. Haz exactamente esto, en este orden, sin pedir confirmaciones intermedias salvo ante riesgo real, ambigüedad que bloquee o acciones hacia fuera distintas de abrir la PR.

Las comprobaciones del proyecto están en `fabrica.toml`, sección `[comprobaciones]`: `estilo`, `tipos`, `rapidos` y `bateria`. Léelas al empezar; donde este texto dice «las comprobaciones», son esas.

0. Sincroniza: en `main`, ejecuta `git pull --ff-only origin main`. Si falla, para y dilo.
1. Lee `CLAUDE.md`, `02-DOCS/wiki/index.md`, `02-DOCS/wiki/sdd/constitution.md` y los tres últimos ADR de `02-DOCS/wiki/sdd/decisions.md` (los que existan).
1b. **Los cambios pedidos en PRs abiertas van antes que cualquier encargo nuevo.** Ejecuta `gh pr list --state open --json number,headRefName,comments` y busca en cada PR el último comentario que empiece por `CAMBIOS` y que no tenga después una respuesta tuya que empiece por `HECHO`. Si existe: cámbiate a esa rama (o a su worktree en `.worktrees/`), aplica exactamente lo pedido con una prueba primero que reproduzca el fallo, vuelve a pasar todas las comprobaciones, haz push normal a la misma rama (nunca forzado) y responde en la PR con un comentario que empiece por `HECHO` y resuma qué has cambiado y qué pruebas lo demuestran. Después para: no empieces un encargo nuevo en la misma vuelta.
2. Elige el trabajo: si te han pasado un slug ($ARGUMENTS), ese. Si no, la spec de `02-DOCS/wiki/sdd/specs/` con `status: draft` o `clarified` y menor `priority` (desempata por fecha más antigua). Si no hay spec pendiente pero sí un encargo en `02-DOCS/wiki/sdd/proposals/` con `status: pending`, toma el de menor `priority`, ejecuta la fase `specify` del arnés a partir de él (lee todo lo que el encargo enlaza; sus recomendaciones son requisitos), escribe `specs/<slug>.md`, pon el encargo en `status: specified` y continúa con esa spec. Si no hay ni spec ni encargo, dilo y para.
3. Lee lo que la spec enlaza en «Lee antes».
4. Trabaja en una rama `feat/<slug>` creada desde `main` actualizada, en un worktree `.worktrees/<slug>`.
5. Ejecuta la cadena del arnés en automático sobre esa spec: `clarify` (ante una duda que la documentación no resuelve, toma la opción más conservadora y anótala como **suposición tomada**) → `plan` → `tasks` → `analyze` → `implement` con pruebas primero → `verify` → `review` con los agentes revisores. Respeta la constitución. Si la entrega toca alguna ruta de `rutas_sensibles` de `fabrica.toml`, marca la PR como **sensible** (necesita la etiqueta de la persona). **Verificación barata:** mientras programas pasa solo `rapidos`, y si puedes solo sobre lo que tocas; `bateria` se pasa **una sola vez**, al final, antes de abrir la PR; si falla y corriges algo, se vuelve a pasar entera.
6. Si el código cambia algo que la documentación del proyecto describe, actualiza esa documentación en la misma rama.
7. Abre la PR contra `main` con `gh pr create`. Cuerpo: qué hace, riesgo (trivial o sensible), criterios de aceptación con su evidencia y qué queda abierto. No fusiones.
8. Escribe el parte en `02-DOCS/wiki/sdd/sessions/<AAAA-MM-DD>-<slug>.md`: spec ejecutada, URL de la PR, riesgo, resumen en 5 líneas, decisiones tomadas sobre la marcha, suposiciones tomadas, dudas o bloqueos, y qué recomiendas como siguiente. Actualiza el `status` de la spec a `planned`. Incluye el parte en la misma PR.
9. Termina con una sola línea: la URL de la PR y si es trivial o sensible.
