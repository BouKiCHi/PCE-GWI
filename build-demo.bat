@echo off
cd /d "%~dp0"
for %%F in (six loop fx env banks mod tie repeat-edge control lfo) do (
  python -B gwi2pce.py --auto-start tests/test-%%F.gwi -o output/test-%%F
  if errorlevel 1 exit /b 1
)
python -B gwi2pce.py --auto-start tests/test-banks.gwi -o output/test-banks --no-compress
if errorlevel 1 exit /b 1
python -B tests/make_pcm_fixture.py
if errorlevel 1 exit /b 1
python -B gwi2pce.py --auto-start output/pcm-probe/test-pcm.gwi
if errorlevel 1 exit /b 1
python -B gwi2pce.py --auto-start output/pcm-probe/test-mixed.gwi
if errorlevel 1 exit /b 1
python -B -m unittest -v tests.test_gwi2pce
