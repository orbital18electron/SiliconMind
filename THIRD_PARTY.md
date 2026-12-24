# Third-party components and data

The Apache License 2.0 in LICENSE covers SiliconMind’s original code.
Third-party components retain their own licenses. The source distribution
and Python wheel exclude installed dependency trees, compiled frontend
assets, model checkpoints, raw benchmark inputs and experiment outputs.

| Component | How it is used | Source of terms |
|---|---|---|
| Python libraries including NumPy, Matplotlib, FastAPI, Pydantic, Uvicorn and PyTorch | Installed separately depending on extras | Installed package metadata and license files. Versions and sources are in uv.lock. |
| Next.js, React, React DOM, Lucide and Inter | Installed by npm and bundled by the local frontend build | web/package-lock.json and the corresponding npm packages, including @fontsource-variable/inter |
| Yosys, OpenROAD and Nangate45 | External synthesis, routing and technology inputs | [Platform and tool setup](docs/v08.md) |
| ISCAS’89 Verilog from LogikBench | Optional download for research reproduction | [Pinned upstream files](https://github.com/zeroasiccorp/logikbench/tree/58539b81d9c622a6b55a4cabde5d6b1288b9fe1e/logikbench/benchmarks/iscas89) |

Before redistributing a compiled frontend, environment or dataset, review
the included components and retain the notices for that distribution.
The supplied release artifacts contain source for the frontend only in
the source archive. No external EDA tools or libraries are bundled.
