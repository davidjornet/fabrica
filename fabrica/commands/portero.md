---
description: "Instala, arranca, para o quita el portero: el programa que comprueba cada entrega en tu ordenador sin gastar minutos de GitHub."
argument-hint: "[instalar | estado | parar | arrancar | quitar]"
---
Ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" $ARGUMENTS` desde la carpeta del proyecto (sin argumento, `estado`).

Cuenta el resultado en llano, a una persona sin conocimientos técnicos. Recuerda siempre estas tres cosas cuando instales:

- El portero solo se instala si el proyecto es **privado**: ejecuta en este ordenador el código de cada entrega.
- Dar a otra persona permiso de escritura en el proyecto equivale a dejarle ejecutar código en este ordenador. Antes de hacer público el proyecto o de añadir colaboradores, hay que quitar el portero (`/fabrica:portero quitar`).
- Con el ordenador apagado o dormido, las entregas esperan en cola y arrancan solas al encenderlo. GitHub las da por fallidas si pasan más de 24 horas esperando: entonces hay que relanzarlas.
