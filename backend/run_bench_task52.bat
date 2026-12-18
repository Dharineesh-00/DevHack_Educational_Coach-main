@echo off
set PYTHON=D:\Kaviya\Onedrive\OneDrive\Desktop\GenAI\.venv\Scripts\python.exe
set LLM_PROVIDER=offline
%PYTHON% --version
%PYTHON% eval/run_benchmark.py --modes single,multi
