@echo off
REM Liga a aplicacao (coletor + tela web). Feche esta janela para desligar.
cd /d "%~dp0"
docker compose up --build
pause
