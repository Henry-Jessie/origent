#!/usr/bin/env bash
set -euo pipefail

suite_file="src/test/scala/chiselTests/HwePopCountPowerOfTwoRegressionSpec.scala"
temp_dir="$(mktemp -d)"
run_log="$temp_dir/sbt-regression.log"

cleanup() {
  rm -f "$suite_file"
  rm -rf "$temp_dir"
}
trap cleanup EXIT

cat > "$suite_file" <<'SCALA'
package chiselTests

import chisel3._
import chisel3.experimental.RawModule
import chisel3.util.PopCount

class HwePopCountPowerOfTwoModule extends RawModule {
  val in = IO(Input(UInt(4.W)))
  val result = PopCount(in.asBools)
  val out = IO(Output(UInt()))
  out := result

  val actualWidth = result.getWidth
  println("HWE_BENCH_RESULTS_START")
  if (actualWidth == 3) {
    println(s"HWE_REGRESSION_POPCOUNT_WIDTH_4_PASS actual=$actualWidth expected=3")
    println("TEST: popcount_power_of_two_width PASS")
    println("HWE_BENCH_RESULTS_END")
  } else {
    println(s"HWE_REGRESSION_POPCOUNT_WIDTH_4_FAIL actual=$actualWidth expected=3")
    println("TEST: popcount_power_of_two_width FAIL")
    println("HWE_BENCH_RESULTS_END")
    require(actualWidth == 3, s"PopCount of four inputs inferred width $actualWidth instead of 3")
  }
}

class HwePopCountPowerOfTwoRegressionSpec extends ChiselFlatSpec {
  "PopCount" should "retain the correct width for a power-of-two input count" in {
    elaborate(new HwePopCountPowerOfTwoModule)
  }
}
SCALA

set +e
sbt "chiselFrontend/clean" "chiselFrontend/compile" \
  "testOnly chiselTests.HwePopCountPowerOfTwoRegressionSpec" 2>&1 | tee "$run_log"
sbt_returncode="${PIPESTATUS[0]}"
set -e

if [[ "$sbt_returncode" -eq 0 ]] && \
   grep -Fq "HWE_REGRESSION_POPCOUNT_WIDTH_4_PASS actual=3 expected=3" "$run_log"; then
  exit 0
fi

echo "HWE_REGRESSION_POPCOUNT_WIDTH_4_ERROR dynamic test did not pass as expected" >&2
exit 2
