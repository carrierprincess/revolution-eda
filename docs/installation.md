# Installation

RevoEDA runs from a source checkout. It needs Python 3.12 to 3.14 and
[Poetry](https://python-poetry.org/docs/#installation).

```bash
git clone https://github.com/carrierprincess/revolution-eda.git
cd revolution-eda
poetry install
poetry run revoeda
```

The first launch creates a starter project with the bundled IHP SG13G2 kit and opens an
inverter schematic and its layout.

Simulation uses [ngspice](https://ngspice.sourceforge.io/), which is installed separately
and must be on the `PATH`.

## Troubleshooting

### `revoeda` command not found

Start the application with `poetry run revoeda` from the checkout.

### Unsupported Python version

Check that you are using Python 3.12, 3.13 or 3.14.
