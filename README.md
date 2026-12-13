# QSPI IP Core with Wishbone Interface and Flash Simulation Model

SPI/QSPI master IP core written in [PyRTL](https://github.com/UCSBarchlab/PyRTL), with a Wishbone B4 register interface, TX/RX FIFOs and a cycle-level simulation model of an S25FL256L serial NOR flash. Developed as my bachelor thesis at the Institute of Embedded Systems, Hamburg University of Technology (TUHH), 2025.

Thesis (German): *Entwicklung eines QSPI IP-Cores und Flash-Speicher Simulationsmodells mit Wishbone Interface*, see [`docs/bachelor-thesis.pdf`](docs/bachelor-thesis.pdf) and the [defense slides](docs/defense-slides.pdf).

## Features

- **SPI master:** all four SPI modes (CPOL/CPHA), configurable clock divider (`sckdiv`)
- **QSPI mode:** four data lines, 4x throughput compared to single SPI
- **Wishbone B4 slave interface:** register map compatible with the SiFive FU740 SPI controller
- **FIFOs:** 32-byte TX and RX FIFOs with watermark interrupts
- **Flash model:** S25FL256L (SPI and QSPI) with RDID, RDSR1, WREN, WRDI, CLSR, READ, PP, SE, BE, HBE, CE, QPIEN/QPIEX, QIOR
- **Dual SPI:** two masters behind a Wishbone address decoder, used for mirrored writes, data migration between flashes and RAID-0 striping

## Repository layout

```
├── src/                    PyRTL hardware modules
│   ├── spi_master.py       SPI/QSPI master with Wishbone interface
│   ├── fifo.py             FIFO with watermark logic
│   ├── flash.py            S25FL256L flash simulation model
│   └── wb_masters/         Wishbone master sequences (RDID, WREN, PP, SE, QSPI, ...)
├── tests/                  Executable testbenches
│   └── testbench_output/   Console output of the reference runs
├── utils/                  Wishbone helpers and address decoder
├── artifacts/              VCD waveforms of all testbench runs
└── docs/                   Thesis and defense slides
```

## Getting started

```bash
pip install -r requirements.txt

python tests/fifo_testbench.py          # FIFO unit tests
python tests/flash_testbench.py         # flash model tests
python tests/spi_testbench.py           # SPI master integration tests
python tests/spi_multi_testbench.py     # dual SPI tests
python tests/wb_master_testbench.py     # Wishbone master sequences
```

Each testbench writes its waveforms to `artifacts/<testbench>/` (open them with e.g. GTKWave). The waveforms and console outputs of the reference runs are already included, so the results can be inspected without running anything.

## Test coverage

| Testbench | Covers |
|---|---|
| SPI master (11 tests) | SPI modes 0–3, flash commands (RDID, RDSR1, WREN, WRDI, CLSR, PP, READ, SE, BE, HBE, CE), FIFO watermarks and interrupts, 128-byte page program with watermark-based refill, QSPI mode (QPIEN/QPIEX, RDID, PP, QIOR, SE, BE, HBE, CE) |
| Dual SPI (8 tests) | decoder routing, separate clock configuration, independent chip selects, parallel RDID, mirror write, data migration flash 0 → flash 1, RAID-0 striping |
| FIFO (5 tests) | read/write, watermark logic, simultaneous read/write, overflow and underflow protection |

## Technical details

| | |
|---|---|
| HDL | PyRTL (Python) |
| Bus | Wishbone B4 (classic and pipelined) |
| Flash model | S25FL256L, 64 KB simulated memory (extendable) |
| FIFO depth | 32 bytes TX / 32 bytes RX |
| SPI clock | configurable via `sckdiv` register |

## Author

Canay Acikgöz. Supervisors: Prof. Dr. Heiko Falk, Dipl.-Ing. Wolfgang Brandt (TUHH, Institute of Embedded Systems).
