# Engauge Digitizer – Python Port

[![Python tests](https://github.com/Paxipu/engauge-digitizer-python-port/actions/workflows/ci.yml/badge.svg)](https://github.com/Paxipu/engauge-digitizer-python-port/actions/workflows/ci.yml)
[![License: GPL-2.0-or-later](https://img.shields.io/badge/License-GPL--2.0--or--later-blue.svg)](LICENSE)

> This repository contains a complete Python port of Engauge Digitizer 13.0,
> created, tested, and further developed with artificial intelligence.

This independent PyQt6 application digitizes curves from plots and diagrams,
calibrates linear and logarithmic coordinate systems, traces colored lines,
fits mathematical models, interpolates data, displays extrapolations, and
exports values for Excel or other analysis tools. The interface can be
switched live between German and English.

> Dieses Repository enthält eine vollständige Portierung von Engauge Digitizer
> 13.0 nach Python, die mithilfe künstlicher Intelligenz erstellt, geprüft und
> weiterentwickelt wurde.

## Quick start

```powershell
cd engauge_python
python -m pip install -r requirements.txt
python main.py
```

Prebuilt Windows programs are available under
[Releases](https://github.com/Paxipu/engauge-digitizer-python-port/releases).
The detailed German documentation, CLI examples, build instructions, format
limits, and feature descriptions are in
[engauge_python/README.md](engauge_python/README.md) and
[engauge_python/ANLEITUNG.txt](engauge_python/ANLEITUNG.txt).

## Repository layout

- `engauge_python/` – application source, GUI, CLI, tests, and Windows build
- `test/` – original Engauge `.dig`/XML projects and reference exports used by
  the regression suite
- `LICENSE` – GNU General Public License version 2

Run the verified source checks from `engauge_python/`:

```powershell
python -m pip install -r requirements-dev.txt
python -m ruff check main.py core fileio gui contrib tests
python -m pytest -q tests
build.bat --ci
```

## Origin and license

The original Engauge Digitizer was created by
[Mark Mitchell](https://github.com/markummitchell/engauge-digitizer).
This modified Python port is an independent derivative project and is not the
official original application. It is distributed under
[GPL-2.0-or-later](LICENSE), the same license family as the original.
