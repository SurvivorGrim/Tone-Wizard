@echo off
rem Tone Wizard installer for Windows - double-click to start
title Tone Wizard installer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1" %*
