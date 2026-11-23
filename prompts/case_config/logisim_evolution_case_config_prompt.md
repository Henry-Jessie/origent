# logisim-evolution repository addendum

Use this addendum with `common_case_config_prompt.md` and the authoritative
`references/case-validation-contract.md`. It describes repository capabilities and
historical traps; it does not replace the contract or prescribe a particular PR's
test.

## Repository and profiles

- Repository: `logisim-evolution/logisim-evolution`
- Template import: `harness.repos.java.logisim_evolution:template`
- Workdir in every image/container: `/workspace/logisim-evolution`
- Profile `ant-jdk8` — base image `hwe-logisim-evolution-ant-jdk8:v1`
- Profile `gradle-jdk11` — base image `hwe-logisim-evolution-gradle-jdk11:v1`
- Profile `gradle-jdk16` — base image `hwe-logisim-evolution-gradle-jdk16:v1`
- Profile `gradle-jdk21` — base image `hwe-logisim-evolution-gradle-jdk21:v1`

Select exactly one existing profile for the supplied base commit:

| Profile | Historical boundary and evidence | Build/runtime |
| --- | --- | --- |
| `ant-jdk8` | Before the December 2018 project restructure (candidates 153 and 159); top-level `build.xml`, `src/com`, vendored `libs/*.jar`, Java source/target 1.7 | Eclipse Temurin 8, Ant 1.10, JUnit 4.12 jar in `libs` |
| `gradle-jdk11` | Gradle candidates with Java source/target 8, 9, or 11 (2018–June 2021); Gradle wrapper 5.0–7.0.2 | Eclipse Temurin 11; wrapper downloads Gradle 5–7; JUnit 4 then Vintage/JUnit 5 dependencies |
| `gradle-jdk16` | Gradle candidates with Java source/target 14 or 16 (August 2021–April 2024); wrappers 7.0.2–8.5 | Eclipse Temurin 16; wrapper downloads Gradle 7–8; JUnit 5 and Mockito |
| `gradle-jdk21` | Java source/target 21 candidates (September 2024 onward); wrappers 8.10–9.5.1 | Eclipse Temurin 21; wrapper downloads Gradle 8–9; JUnit 5 and Mockito |

The template clones full history (all candidate base SHAs are reachable from
`main`) and does not use submodules. Do not add another profile for an individual
case. If a supplied commit genuinely cannot build in its mapped epoch, classify a
durable capability problem as `repo_template_needs_update` with evidence.

## Build and preparation guidance

For Ant commits, a complete preparation normally verifies `build.xml`, confirms the
`libs` directory, and runs `ant compile` (or the narrower generated preparation
needed by the case). The old tree has no Gradle wrapper and uses the `src/com` layout.
Legacy Ant harnesses that execute localized component factories need the repository
`resources` directory on the runtime classpath. Some old FPGA model convenience
constructors call `Set` before their internal pin map is initialized; when probing
those APIs dynamically, use the public no-argument constructor followed by `Set`.
For Gradle commits, verify `build.gradle.kts` and executable `gradlew`, then use
`./gradlew --no-daemon --console=plain` with the wrapper selected by that commit.
`compileJava`, `compileTestJava`, `testClasses`, and focused `test --tests ...` are
useful tasks. Several eras run generated-resource tasks (`genBuildInfo`,
`genVhdlSyntax`, `genFiles`) as dependencies of compilation; do not bypass them when
the affected behavior needs generated sources/resources.

Gradle/JVM downloads must use the Docker-provided proxy variables. The repository
template derives temporary `JAVA_TOOL_OPTIONS` proxy properties during preparation;
case scripts should leave that environment intact and must not hard-code an endpoint.
Do not run build systems or tests on the host; the local executor builds the
prepared image and supplies fresh containers with host networking, 8 CPUs, and 64 GiB.

## Test design

Inspect the supplied `gold.patch`, issue context, and base sources to identify one
observable behavior. Prefer a focused dynamic route:

- run an existing JUnit 4/JUnit 5 test class or add an ephemeral test source under a
  temporary directory and invoke the repository's compiler/test runner;
- for simulator or parser changes, invoke the relevant Java API/CLI and assert
  semantic output (values, state transitions, generated HDL, or documented warning
  category), not source text or a particular implementation;
- for HDL-generator changes, use the installed Icarus/Verilator/GHDL tools when the
  case's behavior requires compilation or simulation;
- for GUI/model changes, exercise the model classes headlessly where possible;
  `xvfb-run` is available when a real AWT surface is necessary.

`test.sh` must fail on the unpatched base for the intended behavioral assertion and
pass after the gold patch. `regression.sh` must be a separate, meaningful related
check that passes in both states. Each script must create its own temporary inputs
and leave no auxiliary test files in the repository. Do not use `git apply`, reset or
checkout commands, patch paths, source/diff inspection, or gold-specific diagnostics
to decide outcomes. Emit parseable `HWE_BENCH_RESULTS_START/END` markers when useful.

Historical traps include the Ant-to-Gradle source-layout change, Java 9/11/14/16/21
source-level changes, Gradle wrapper versions that require the mapped JDK, the switch
from JUnit 4 to JUnit 5, generated HDL/resource tasks, and old vendored libraries.
The `gradle-jdk16` profile intentionally opens `java.base/java.util` to unnamed
modules because Gradle 7.0.2-era Kotlin build logic reflectively accesses
`ResourceBundle`; do not remove or duplicate this compatibility option in a case.
Keep commit-specific dependency installation, generated-code setup, and test command
selection in the case-owned `prepare_script`, `test.sh`, and `regression.sh`; never
move those decisions into this repository template.

## Required validation

Use the supplied local executor once for the case. It renders a case-owned prepared
image from the selected profile, verifies metadata, and runs `base_test`,
`base_regression`, `gold_test`, and `gold_regression` in four fresh local Docker
containers with the template workdir and `8 CPU / 64Gi` resources. Record all fields
and statuses exactly as defined in `references/case-validation-contract.md`; use
`success` only for the required fail/pass/pass/pass matrix and successful
preparation. A successful generation result without independent reverify is not
accepted.
