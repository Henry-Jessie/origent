# Repository Catalog (90 Hardware Repositories)

OriGent covers **90 open-source hardware-engineering repositories** spanning five domains (EDA software, firmware and embedded software, hardware DSLs and generators, RTL design and IP, and simulation and verification), with **148 reusable toolchain profiles** under `harness/repos/` and **18,257** total synthesized task environments in the historical source pool.

SFT and RL are strictly separated at the **repository level**:
- **SFT pool (`SFT`, 67 repositories)**: 10,058 candidate environments → **8,861** exported Harbor tasks (62 repos) and **8,447** verified trajectories (61 repos) released together in `OriGent-SFT-Data`.
- **RL pool (`RL`, 23 repositories)**: 8,199 candidate environments → **2,163** screened RL tasks and **2,159** deduplicated OCI images released together in `OriGent-RL-Data`.
- **Held-out HWE-Bench (6 repositories)**: `ibex`, `cva6`, `caliptra-rtl`, `rocket-chip`, `XiangShan`, and `opentitan` are excluded from all training pools.

## Rendering Any Profile

```bash
python3 scripts/render_repo_template.py \
  --template <Template Spec> \
  --profile <Profile Name> \
  --output-dir build/<repo>-<profile>
docker build --network host -t <image-tag> build/<repo>-<profile>
```

## Complete 90-Repository Table

| # | Repository | Domain | Split | Pool Tasks | Profiles (`harness/repos/`) | Workdir | Template Spec |
| ---: | --- | --- | --- | ---: | --- | --- | --- |
| 1 | [llvm/circt](https://github.com/llvm/circt) | EDA software | `SFT` | 2,619 | `gcc12-exact-llvm` | `/workspace/circt` | `harness.repos.cpp.circt:template` |
| 2 | [The-OpenROAD-Project/OpenROAD](https://github.com/The-OpenROAD-Project/OpenROAD) | EDA software | `SFT` | 772 | `current-ubuntu24-cxx20`, `legacy-ubuntu20-boost186-cmake39`, `legacy-ubuntu20-cmake39`, `modern-ubuntu22-cxx17` | `/workspace/openroad` | `harness.repos.verilog.openroad:template` |
| 3 | [YosysHQ/yosys](https://github.com/YosysHQ/yosys) | EDA software | `RL` | 705 | `gcc12-make` | `/workspace/yosys` | `harness.repos.cpp.yosys:template` |
| 4 | [chipsalliance/Surelog](https://github.com/chipsalliance/Surelog) | EDA software | `SFT` | 566 | `gcc11-cmake-history` | `/workspace/surelog` | `harness.repos.cpp.surelog:template` |
| 5 | [Xilinx/mlir-aie](https://github.com/Xilinx/mlir-aie) | EDA software | `SFT` | 350 | `gcc12-exact-llvm` | `/workspace/mlir-aie` | `harness.repos.c.mlir_aie:template` |
| 6 | [verilog-to-routing/vtr-verilog-to-routing](https://github.com/verilog-to-routing/vtr-verilog-to-routing) | EDA software | `SFT` | 314 | `legacy-gcc9-cmake`, `modern-gcc12-cmake` | `/workspace/vtr-verilog-to-routing` | `harness.repos.cpp.vtr_verilog_to_routing:template` |
| 7 | [YosysHQ/nextpnr](https://github.com/YosysHQ/nextpnr) | EDA software | `RL` | 272 | `gcc13-cmake`, `legacy-gcc11-py310-cmake`, `legacy-gcc9-py38-cmake` | `/workspace/nextpnr` | `harness.repos.cpp.nextpnr:template` |
| 8 | [siliconcompiler/siliconcompiler](https://github.com/siliconcompiler/siliconcompiler) | EDA software | `RL` | 163 | `legacy-py39-setuptools`, `modern-py311-pep621` | `/workspace/siliconcompiler` | `harness.repos.python.siliconcompiler:template` |
| 9 | [chipsalliance/UHDM](https://github.com/chipsalliance/UHDM) | EDA software | `SFT` | 147 | `gcc12-cmake-make` | `/workspace/uhdm` | `harness.repos.cpp.uhdm:template` |
| 10 | [MikePopoloski/slang](https://github.com/MikePopoloski/slang) | EDA software | `SFT` | 145 | `legacy-gcc9`, `modern-gcc12` | `/workspace/slang` | `harness.repos.cpp.slang:template` |
| 11 | [f4pga/f4pga-arch-defs](https://github.com/f4pga/f4pga-arch-defs) | EDA software | `RL` | 126 | `ubuntu22-py310-hdl` | `/workspace/f4pga-arch-defs` | `harness.repos.jupyter_notebook.f4pga_arch_defs:template` |
| 12 | [google/xls](https://github.com/google/xls) | EDA software | `SFT` | 74 | `bazelisk-history` | `/workspace/xls` | `harness.repos.cpp.xls:template` |
| 13 | [YosysHQ/apicula](https://github.com/YosysHQ/apicula) | EDA software | `SFT` | 73 | `python311-yowasp` | `/workspace/apicula` | `harness.repos.python.apicula:template` |
| 14 | [najaeda/naja](https://github.com/najaeda/naja) | EDA software | `SFT` | 66 | `ubuntu22-cmake-cxx20` | `/workspace/naja` | `harness.repos.verilog.naja:template` |
| 15 | [chipsalliance/verible](https://github.com/chipsalliance/verible) | EDA software | `SFT` | 64 | `bazelisk-history` | `/workspace/verible` | `harness.repos.cpp.verible:template` |
| 16 | [VHDL-LS/rust_hdl](https://github.com/VHDL-LS/rust_hdl) | EDA software | `SFT` | 60 | `legacy`, `stable` | `/workspace/rust_hdl` | `harness.repos.rust.rust_hdl:template` |
| 17 | [f4pga/prjxray](https://github.com/f4pga/prjxray) | EDA software | `SFT` | 58 | `py36-gcc8-cmake` | `/workspace/prjxray` | `harness.repos.python.prjxray:template` |
| 18 | [FPGA-Research/FABulous](https://github.com/FPGA-Research/FABulous) | EDA software | `SFT` | 33 | `legacy-py311`, `modern-py312` | `/workspace/fabulous` | `harness.repos.python.fabulous:template` |
| 19 | [efabless/openlane2](https://github.com/efabless/openlane2) | EDA software | `SFT` | 17 | `classic-openlane20-py311`, `modern-openlane22-py311` | `/workspace/openlane2` | `harness.repos.python.openlane2:template` |
| 20 | [The-OpenROAD-Project/OpenLane](https://github.com/The-OpenROAD-Project/OpenLane) | EDA software | `SFT` | 14 | `centos7-openlane-eda`, `legacy-2021-openlane` | `/workspace/openlane` | `harness.repos.python.openlane:template` |
| 21 | [ferrandi/PandA-bambu](https://github.com/ferrandi/PandA-bambu) | EDA software | `SFT` | 4 | `gcc7-bionic-legacy`, `gcc8-bionic-modern` | `/workspace/panda-bambu` | `harness.repos.cpp.panda_bambu:template` |
| 22 | [apache/nuttx](https://github.com/apache/nuttx) | Firmware and embedded software | `RL` | 2,267 | `host-sim-gcc11` | `/workspace/nuttx` | `harness.repos.c.nuttx:template` |
| 23 | [Xilinx/XRT](https://github.com/Xilinx/XRT) | Firmware and embedded software | `SFT` | 1,469 | `ubuntu22-gcc11-cmake` | `/workspace/xrt` | `harness.repos.cpp.xrt:template` |
| 24 | [RT-Thread/rt-thread](https://github.com/RT-Thread/rt-thread) | Firmware and embedded software | `RL` | 534 | `legacy-py2-scons3-gcc11`, `modern-py3-scons4-gcc11` | `/workspace/rt-thread` | `harness.repos.c.rt_thread:template` |
| 25 | [probe-rs/probe-rs](https://github.com/probe-rs/probe-rs) | Firmware and embedded software | `RL` | 385 | `rustup-history` | `/workspace/probe-rs` | `harness.repos.rust.probe_rs:template` |
| 26 | [embassy-rs/embassy](https://github.com/embassy-rs/embassy) | Firmware and embedded software | `RL` | 306 | `rustup-history` | `/workspace/embassy` | `harness.repos.rust.embassy:template` |
| 27 | [chipsalliance/caliptra-mcu-sw](https://github.com/chipsalliance/caliptra-mcu-sw) | Firmware and embedded software | `RL` | 221 | `nightly_2024_10`, `nightly_2025_02`, `stable_1_85` | `/workspace/caliptra-mcu-sw` | `harness.repos.rust.caliptra_mcu_sw:template` |
| 28 | [ZigEmbeddedGroup/microzig](https://github.com/ZigEmbeddedGroup/microzig) | Firmware and embedded software | `SFT` | 126 | `zig-toolchain-history` | `/workspace/microzig` | `harness.repos.zig.microzig:template` |
| 29 | [FreeRTOS/FreeRTOS-Kernel](https://github.com/FreeRTOS/FreeRTOS-Kernel) | Firmware and embedded software | `SFT` | 121 | `host-cross-gcc11` | `/workspace/freertos-kernel` | `harness.repos.c.freertos_kernel:template` |
| 30 | [earlephilhower/arduino-pico](https://github.com/earlephilhower/arduino-pico) | Firmware and embedded software | `RL` | 120 | `pqt-linux-x86_64` | `/workspace/arduino-pico` | `harness.repos.c.arduino_pico:template` |
| 31 | [riscv-collab/riscv-openocd](https://github.com/riscv-collab/riscv-openocd) | Firmware and embedded software | `SFT` | 102 | `gcc11-autotools` | `/workspace/riscv-openocd` | `harness.repos.c.riscv_openocd:template` |
| 32 | [modm-io/modm](https://github.com/modm-io/modm) | Firmware and embedded software | `SFT` | 80 | `legacy-gcc9`, `modern-gcc12`, `recent-gcc14` | `/workspace/modm` | `harness.repos.cpp.modm:template` |
| 33 | [Xilinx/PYNQ](https://github.com/Xilinx/PYNQ) | Firmware and embedded software | `SFT` | 53 | `py38-gnu-hdl` | `/workspace/pynq` | `harness.repos.jupyter_notebook.pynq:template` |
| 34 | [esp-rs/esp-hal](https://github.com/esp-rs/esp-hal) | Firmware and embedded software | `RL` | 41 | `rustup-multitarget` | `/workspace/esp-hal` | `harness.repos.rust.esp_hal:template` |
| 35 | [Limine-Bootloader/Limine](https://github.com/Limine-Bootloader/Limine) | Firmware and embedded software | `SFT` | 34 | `x86-llvm14-gcc11` | `/workspace/limine` | `harness.repos.c.limine:template` |
| 36 | [oreboot/oreboot](https://github.com/oreboot/oreboot) | Firmware and embedded software | `SFT` | 29 | `legacy-unpinned`, `pinned-make`, `workspace-xtask` | `/workspace/oreboot` | `harness.repos.rust.oreboot:template` |
| 37 | [riscv-software-src/opensbi](https://github.com/riscv-software-src/opensbi) | Firmware and embedded software | `SFT` | 18 | `riscv-gcc10-qemu6` | `/workspace/opensbi` | `harness.repos.c.opensbi:template` |
| 38 | [GlasgowEmbedded/glasgow](https://github.com/GlasgowEmbedded/glasgow) | Firmware and embedded software | `SFT` | 15 | `legacy-setuptools-py39`, `pdm-py311`, `pdm-py313` | `/workspace/glasgow` | `harness.repos.python.glasgow:template` |
| 39 | [trabucayre/openFPGALoader](https://github.com/trabucayre/openFPGALoader) | Firmware and embedded software | `SFT` | 12 | `cmake-ninja` | `/workspace/openfpgaloader` | `harness.repos.cpp.openfpgaloader:template` |
| 40 | [rustsbi/rustsbi](https://github.com/rustsbi/rustsbi) | Firmware and embedded software | `SFT` | 10 | `legacy-platform`, `library-history`, `prototyper` | `/workspace/rustsbi` | `harness.repos.rust.rustsbi:template` |
| 41 | [clash-lang/clash-compiler](https://github.com/clash-lang/clash-compiler) | Hardware DSLs and generators | `RL` | 353 | `stack-cabal-multighc` | `/workspace/clash-compiler` | `harness.repos.haskell.clash_compiler:template` |
| 42 | [veryl-lang/veryl](https://github.com/veryl-lang/veryl) | Hardware DSLs and generators | `SFT` | 353 | `rust179-cargo3`, `rust191-cargo4`, `rust192-cargo4` | `/workspace/veryl` | `harness.repos.rust.veryl:template` |
| 43 | [chipsalliance/chisel](https://github.com/chipsalliance/chisel) | Hardware DSLs and generators | `SFT` | 281 | `mill-jdk21`, `sbt-jdk8` | `/workspace/chisel` | `harness.repos.scala.chisel:template` |
| 44 | [fastmachinelearning/hls4ml](https://github.com/fastmachinelearning/hls4ml) | Hardware DSLs and generators | `SFT` | 172 | `classic-py38-setuptools`, `legacy-py27-scripts`, `modern-py310-pyproject` | `/workspace/hls4ml` | `harness.repos.python.hls4ml:template` |
| 45 | [amaranth-lang/amaranth](https://github.com/amaranth-lang/amaranth) | Hardware DSLs and generators | `RL` | 128 | `unified-py311` | `/workspace/amaranth` | `harness.repos.python.amaranth:template` |
| 46 | [SpinalHDL/SpinalHDL](https://github.com/SpinalHDL/SpinalHDL) | Hardware DSLs and generators | `RL` | 118 | `legacy-sbt-jdk8`, `modern-sbt-mill-jdk17` | `/workspace/spinalhdl` | `harness.repos.scala.spinalhdl:template` |
| 47 | [intel/rohd](https://github.com/intel/rohd) | Hardware DSLs and generators | `SFT` | 98 | `legacy-dart2`, `modern-dart3` | `/workspace/rohd` | `harness.repos.dart.rohd:template` |
| 48 | [pymtl/pymtl3](https://github.com/pymtl/pymtl3) | Hardware DSLs and generators | `SFT` | 54 | `assert-py38-v5016`, `classic-py37-v4036`, `legacy-py27-v4008`, `parallel-py38-v4228` | `/workspace/pymtl3` | `harness.repos.python.pymtl3:template` |
| 49 | [cornell-zhang/allo](https://github.com/cornell-zhang/allo) | Hardware DSLs and generators | `SFT` | 46 | `hcl-llvm18-py312`, `hcl-llvm18-py38`, `integrated-llvm19-py312`, `integrated-llvm21-nanobind-py312`, `integrated-llvm21-pybind-py312`, `legacy-llvm15-py310` | `/workspace/allo` | `harness.repos.python.allo:template` |
| 50 | [UCSBarchlab/PyRTL](https://github.com/UCSBarchlab/PyRTL) | Hardware DSLs and generators | `SFT` | 39 | `legacy-py39-setuptools`, `modern-py311-uv` | `/workspace/pyrtl` | `harness.repos.python.pyrtl:template` |
| 51 | [stnolting/neorv32](https://github.com/stnolting/neorv32) | RTL design and IP | `RL` | 295 | `ghdl6-riscv15` | `/workspace/neorv32` | `harness.repos.vhdl.neorv32:template` |
| 52 | [enjoy-digital/litex](https://github.com/enjoy-digital/litex) | RTL design and IP | `RL` | 231 | `py310-hdl` | `/workspace/litex` | `harness.repos.python.litex:template` |
| 53 | [analogdevicesinc/hdl](https://github.com/analogdevicesinc/hdl) | RTL design and IP | `RL` | 175 | `iverilog11-make` | `/workspace/hdl` | `harness.repos.verilog.hdl:template` |
| 54 | [black-parrot/black-parrot](https://github.com/black-parrot/black-parrot) | RTL design and IP | `RL` | 163 | `oss-sim-riscv` | `/workspace/black-parrot` | `harness.repos.systemverilog.black_parrot:template` |
| 55 | [slaclab/surf](https://github.com/slaclab/surf) | RTL design and IP | `RL` | 153 | `ghdl6-cocotb2` | `/workspace/surf` | `harness.repos.vhdl.surf:template` |
| 56 | [openhwgroup/cv32e40x](https://github.com/openhwgroup/cv32e40x) | RTL design and IP | `SFT` | 134 | `sv-open-tools` | `/workspace/cv32e40x` | `harness.repos.systemverilog.cv32e40x:template` |
| 57 | [openhwgroup/cvw](https://github.com/openhwgroup/cvw) | RTL design and IP | `SFT` | 123 | `verilator5-riscv-gcc13` | `/workspace/cvw` | `harness.repos.systemverilog.cvw:template` |
| 58 | [lnis-uofu/OpenFPGA](https://github.com/lnis-uofu/OpenFPGA) | RTL design and IP | `SFT` | 107 | `ubuntu22-gcc11-cmake` | `/workspace/openfpga` | `harness.repos.verilog.openfpga:template` |
| 59 | [openhwgroup/cv32e40p](https://github.com/openhwgroup/cv32e40p) | RTL design and IP | `SFT` | 87 | `verilator5-riscv15` | `/workspace/cv32e40p` | `harness.repos.systemverilog.cv32e40p:template` |
| 60 | [bespoke-silicon-group/basejump_stl](https://github.com/bespoke-silicon-group/basejump_stl) | RTL design and IP | `SFT` | 74 | `oss-sim` | `/workspace/basejump_stl` | `harness.repos.systemverilog.basejump_stl:template` |
| 61 | [openhwgroup/cv32e40s](https://github.com/openhwgroup/cv32e40s) | RTL design and IP | `SFT` | 58 | `sv-oss` | `/workspace/cv32e40s` | `harness.repos.systemverilog.cv32e40s:template` |
| 62 | [pulp-platform/ara](https://github.com/pulp-platform/ara) | RTL design and IP | `SFT` | 53 | `legacy-submodules-vlt4`, `modern-bender-vlt5` | `/workspace/ara` | `harness.repos.c.ara:template` |
| 63 | [enjoy-digital/litedram](https://github.com/enjoy-digital/litedram) | RTL design and IP | `SFT` | 45 | `py310-hdl` | `/workspace/litedram` | `harness.repos.python.litedram:template` |
| 64 | [antonblanchard/microwatt](https://github.com/antonblanchard/microwatt) | RTL design and IP | `SFT` | 43 | `ghdl5-vunit-powerpc64` | `/workspace/microwatt` | `harness.repos.verilog.microwatt:template` |
| 65 | [ucb-bar/chipyard](https://github.com/ucb-bar/chipyard) | RTL design and IP | `SFT` | 42 | `legacy-sbt-jdk8-verilator4`, `modern-sbt-jdk20-verilator5` | `/workspace/chipyard` | `harness.repos.scala.chipyard:template` |
| 66 | [lowRISC/sonata-system](https://github.com/lowRISC/sonata-system) | RTL design and IP | `SFT` | 40 | `nix-flake-verilator` | `/workspace/sonata-system` | `harness.repos.cpp.sonata_system:template` |
| 67 | [pulp-platform/axi](https://github.com/pulp-platform/axi) | RTL design and IP | `SFT` | 38 | `bender-v032-verilator5` | `/workspace/axi` | `harness.repos.systemverilog.axi:template` |
| 68 | [pavel-demin/red-pitaya-notes](https://github.com/pavel-demin/red-pitaya-notes) | RTL design and IP | `SFT` | 28 | `oss-c-tcl-rtl` | `/workspace/red-pitaya-notes` | `harness.repos.tcl.red_pitaya_notes:template` |
| 69 | [pulp-platform/common_cells](https://github.com/pulp-platform/common_cells) | RTL design and IP | `SFT` | 26 | `bender-v032-verilator` | `/workspace/common_cells` | `harness.repos.systemverilog.common_cells:template` |
| 70 | [openhwgroup/cv-hpdcache](https://github.com/openhwgroup/cv-hpdcache) | RTL design and IP | `SFT` | 24 | `gcc13-verilator5028-systemc301` | `/workspace/cv-hpdcache` | `harness.repos.systemverilog.cv_hpdcache:template` |
| 71 | [ucb-bar/gemmini](https://github.com/ucb-bar/gemmini) | RTL design and IP | `SFT` | 24 | `sbt-jdk8` | `/workspace/gemmini` | `harness.repos.scala.gemmini:template` |
| 72 | [chipsalliance/i3c-core](https://github.com/chipsalliance/i3c-core) | RTL design and IP | `SFT` | 22 | `py311-verilator-v5` | `/workspace/i3c-core` | `harness.repos.systemverilog.i3c_core:template` |
| 73 | [enjoy-digital/liteeth](https://github.com/enjoy-digital/liteeth) | RTL design and IP | `SFT` | 22 | `legacy-litex2022-py39`, `modern-litex2026-py39` | `/workspace/liteeth` | `harness.repos.python.liteeth:template` |
| 74 | [greatscottgadgets/luna](https://github.com/greatscottgadgets/luna) | RTL design and IP | `SFT` | 20 | `amaranth04-py39`, `amaranth05-py311`, `legacy-nmigen-py39` | `/workspace/luna` | `harness.repos.python.luna:template` |
| 75 | [pulp-platform/cheshire](https://github.com/pulp-platform/cheshire) | RTL design and IP | `SFT` | 20 | `bender027-rv64gcc13-vlt5` | `/workspace/cheshire` | `harness.repos.verilog.cheshire:template` |
| 76 | [pulp-platform/FlooNoC](https://github.com/pulp-platform/FlooNoC) | RTL design and IP | `SFT` | 15 | `unified-py312-bender032` | `/workspace/floonoc` | `harness.repos.systemverilog.floonoc:template` |
| 77 | [riscv-boom/riscv-boom](https://github.com/riscv-boom/riscv-boom) | RTL design and IP | `SFT` | 11 | `legacy-jdk8`, `modern-jdk17` | `/workspace/riscv-boom` | `harness.repos.scala.riscv_boom:template` |
| 78 | [verilator/verilator](https://github.com/verilator/verilator) | Simulation and verification | `RL` | 857 | `gcc12-autotools` | `/workspace/verilator` | `harness.repos.cpp.verilator:template` |
| 79 | [gem5/gem5](https://github.com/gem5/gem5) | Simulation and verification | `RL` | 329 | `gcc11-scons` | `/workspace/gem5` | `harness.repos.cpp.gem5:template` |
| 80 | [riscv-software-src/riscv-isa-sim](https://github.com/riscv-software-src/riscv-isa-sim) | Simulation and verification | `SFT` | 155 | `gcc12-autotools-rv15` | `/workspace/riscv-isa-sim` | `harness.repos.c.riscv_isa_sim:template` |
| 81 | [cocotb/cocotb](https://github.com/cocotb/cocotb) | Simulation and verification | `RL` | 152 | `classic-py38-setuptools`, `legacy-py36-make`, `modern-py311-src` | `/workspace/cocotb` | `harness.repos.python.cocotb:template` |
| 82 | [logisim-evolution/logisim-evolution](https://github.com/logisim-evolution/logisim-evolution) | Simulation and verification | `RL` | 105 | `ant-jdk8`, `gradle-jdk11`, `gradle-jdk16`, `gradle-jdk21` | `/workspace/logisim-evolution` | `harness.repos.java.logisim_evolution:template` |
| 83 | [openhwgroup/core-v-verif](https://github.com/openhwgroup/core-v-verif) | Simulation and verification | `SFT` | 89 | `sv-oss-riscv` | `/workspace/core-v-verif` | `harness.repos.assembly.core_v_verif:template` |
| 84 | [sysprog21/rv32emu](https://github.com/sysprog21/rv32emu) | Simulation and verification | `SFT` | 70 | `gcc11-llvm17-18-riscv15` | `/workspace/rv32emu` | `harness.repos.c.rv32emu:template` |
| 85 | [riscv-non-isa/riscv-arch-test](https://github.com/riscv-non-isa/riscv-arch-test) | Simulation and verification | `SFT` | 52 | `act4-uv`, `legacy-py310` | `/workspace/riscv-arch-test` | `harness.repos.assembly.riscv_arch_test:template` |
| 86 | [VUnit/vunit](https://github.com/VUnit/vunit) | Simulation and verification | `SFT` | 42 | `py310-ghdl6` | `/workspace/vunit` | `harness.repos.vhdl.vunit:template` |
| 87 | [ghdl/ghdl](https://github.com/ghdl/ghdl) | Simulation and verification | `SFT` | 37 | `gnat12-mcode`, `gnat7-legacy-mcode`, `gnat8-legacy-synth` | `/workspace/ghdl` | `harness.repos.vhdl.ghdl:template` |
| 88 | [YosysHQ/sby](https://github.com/YosysHQ/sby) | Simulation and verification | `SFT` | 26 | `legacy-rtlil-alias`, `modern-yosys062` | `/workspace/sby` | `harness.repos.python.sby:template` |
| 89 | [LekKit/RVVM](https://github.com/LekKit/RVVM) | Simulation and verification | `SFT` | 23 | `host-gcc11` | `/workspace/rvvm` | `harness.repos.c.rvvm:template` |
| 90 | [cartesi/machine-emulator](https://github.com/cartesi/machine-emulator) | Simulation and verification | `SFT` | 20 | `bookworm-cxx17`, `bookworm-gcc12-cxx20`, `legacy-grpc-cxx17`, `trixie-gcc14-cxx23` | `/workspace/machine-emulator` | `harness.repos.cpp.machine_emulator:template` |
