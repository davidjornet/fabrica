---
description: "Instala, arranca, para o quita el portero: el programa que comprueba cada entrega en tu ordenador sin gastar minutos de GitHub."
argument-hint: "[instalar [código] | codigo | estado | parar | arrancar | quitar]"
---
Ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/scripts/portero.sh" $ARGUMENTS` desde la carpeta del proyecto (sin argumento, `estado`).

Puede haber un portero en cada ordenador: GitHub reparte el trabajo al que esté libre, y con dos se espera menos. `codigo` lo usa la persona dueña para dar de alta el ordenador de otra; `instalar <código>`, la otra. El código caduca en una hora y da acceso a la nave: que lo pase por un mensaje privado, y no lo escribas en ningún fichero.

Cuenta el resultado en llano, a una persona sin conocimientos técnicos. Recuerda siempre estas tres cosas cuando instales:

- El portero solo se instala si el proyecto es **privado**: ejecuta en este ordenador el código de cada entrega.
- Dar a otra persona permiso de escritura en el proyecto equivale a dejarle ejecutar código en este ordenador. Antes de hacer público el proyecto hay que quitar todos los porteros (`/fabrica:portero quitar` en cada ordenador). Antes de invitar a alguien (`/fabrica:invitar`), que la persona sepa esto y confíe en quien entra.
- Con el ordenador apagado o dormido, las entregas esperan en cola y arrancan solas al encenderlo. GitHub las da por fallidas si pasan más de 24 horas esperando: entonces hay que relanzarlas.
