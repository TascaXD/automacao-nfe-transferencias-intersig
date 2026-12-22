@echo off
setlocal
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "BIN=%LOCALAPPDATA%\Syma\Transferencias\ClienteRdp"
if not exist "%BIN%" mkdir "%BIN%"
"%CSC%" /nologo /platform:x64 /target:exe /out:"%BIN%\ClienteRdp.exe" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:Microsoft.CSharp.dll "%~dp0ClienteRdp.cs"
if errorlevel 1 exit /b %errorlevel%
"%BIN%\ClienteRdp.exe" %*
exit /b %errorlevel%
