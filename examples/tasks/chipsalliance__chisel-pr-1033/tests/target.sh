#!/usr/bin/env bash
set -euo pipefail

suite_file="src/test/scala/chiselTests/HwePopCountTargetWidthSpec.scala"
temp_dir="$(mktemp -d)"
run_log="$temp_dir/sbt-test.log"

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

class HwePopCountTargetModule extends RawModule {
  val in = IO(Input(UInt(3.W)))
  val result = PopCount(in.asBools)
  val out = IO(Output(UInt()))
  out := result

  val actualWidth = result.getWidth
  println("HWE_BENCH_RESULTS_START")
  if (actualWidth == 2) {
    println(s"HWE_TARGET_POPCOUNT_WIDTH_3_PASS actual=$actualWidth expected=2")
    println("TEST: popcount_three_input_minimal_width PASS")
    println("HWE_BENCH_RESULTS_END")
  } else {
    println(s"HWE_TARGET_POPCOUNT_WIDTH_3_FAIL actual=$actualWidth expected=2")
    println("TEST: popcount_three_input_minimal_width FAIL")
    println("HWE_BENCH_RESULTS_END")
    require(actualWidth == 2, s"PopCount of three inputs inferred width $actualWidth instead of 2")
  }
}

class HwePopCountTargetWidthSpec extends ChiselFlatSpec {
  "PopCount" should "infer the minimal width for three inputs" in {
    elaborate(new HwePopCountTargetModule)
  }
}
SCALA

set +e
sbt "chiselFrontend/clean" "chiselFrontend/compile" \
  "testOnly chiselTests.HwePopCountTargetWidthSpec" 2>&1 | tee "$run_log"
sbt_returncode="${PIPESTATUS[0]}"
set -e

if grep -Fq "HWE_TARGET_POPCOUNT_WIDTH_3_FAIL actual=3 expected=2" "$run_log"; then
  exit 1
fi

if [[ "$sbt_returncode" -eq 0 ]] && \
   grep -Fq "HWE_TARGET_POPCOUNT_WIDTH_3_PASS actual=2 expected=2" "$run_log"; then
  exit 0
fi

echo "HWE_TARGET_POPCOUNT_WIDTH_3_ERROR dynamic test did not emit an expected result" >&2
exit 2
