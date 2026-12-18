@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Ambiente virtual ausente. Consulte README.md para criar a .venv.
  goto :falha
)
if /i "%~1"=="--verificar" (
  ".venv\Scripts\python.exe" iniciar.py --verificar
) else (
  ".venv\Scripts\python.exe" iniciar.py
)
if errorlevel 1 goto :falha
popd
exit /b 0

:falha
echo Confira as instrucoes da versao local no README.md.
popd
if /i not "%~1"=="--verificar" pause
exit /b 1
