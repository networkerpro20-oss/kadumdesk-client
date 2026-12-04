# Kadum Soporte y Kadum Técnico

Este repositorio es un fork de [RustDesk](https://github.com/rustdesk/rustdesk) 1.5.3,
distribuido bajo la misma licencia **AGPL-3.0** (ver `LICENCE` en la raíz). Kadum Tech lo usa
para su servicio de soporte remoto Kadum Desk (https://desk.kadum.tech).

RustDesk es © Purslane Tech Pte. Ltd. y sus colaboradores. Kadum no está afiliado a RustDesk.

## Qué cambia respecto a upstream

Todo el cambio vive en `kadum/` y se aplica en tiempo de compilación con
`python3 kadum/apply.py <soporte|tecnico>` sobre un checkout limpio:

- Servidor de ID, llave pública y API de Kadum fijos (no se pueden cambiar desde la app).
- Sin actualizaciones automáticas, sin cambio remoto de configuración, sin túnel TCP,
  terminal, cámara, impresora remota ni descubrimiento en LAN.
- En Windows se ignora la configuración por nombre del ejecutable (`...-host=...,key=....exe`).
- **Kadum Soporte** (para el cliente final): portable, sin instalación, sin ajustes, acepta la
  conexión con un clic, contraseña temporal de 8 caracteres.
- **Kadum Técnico** (para el técnico): permite iniciar sesión con la cuenta de Kadum Desk.
- Nombre, íconos, metadatos de Windows, identificador de Android y enlaces de "Acerca de".

Las variantes están en `kadum/variants/*.json` y los íconos en `kadum/assets/`.

## Compilar

El workflow `.github/workflows/kadum-build.yml` (manual) compila Windows x64 portable y
Android arm64 para ambas variantes y, si se le da una etiqueta, publica una release con
`SHA256SUMS.txt`. Los APK se firman con la llave de Kadum guardada en los secretos del repo.
