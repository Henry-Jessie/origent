#!/usr/bin/env bash
set -euo pipefail

repo_root="$PWD"
workdir="$(mktemp -d)"
testbench="hwe_gpr_issue_tb.vhdl"
trap 'rm -f "$repo_root/$testbench"; rm -rf "$workdir"' EXIT

make -j1 core_tb

cat > "$workdir/hwe_gpr_issue_tb.vhdl" <<'VHDL'
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.common.all;
use work.decode_types.all;

entity hwe_gpr_issue_tb is
end entity hwe_gpr_issue_tb;

architecture behaviour of hwe_gpr_issue_tb is
    signal clk : std_ulogic := '0';
    signal rst : std_ulogic := '1';
    signal complete_in : std_ulogic := '0';
    signal stall_out : std_ulogic;
    signal stopped_out : std_ulogic;
    signal flush_in : std_ulogic := '0';

    signal f_in : Fetch2ToDecode1Type := Fetch2ToDecode1Init;
    signal d_in : Decode1ToDecode2Type := Decode1ToDecode2Init;

    signal e_out : Decode2ToExecute1Type;
    signal m_out : Decode2ToMultiplyType;
    signal div_out : Decode2ToDividerType;
    signal l_out : Decode2ToLoadstore1Type;

    signal r_in : RegisterFileToDecode2Type := (
        read1_data => x"0000000000000011",
        read2_data => x"0000000000000022",
        read3_data => x"0000000000000033"
    );
    signal r_out : Decode2ToRegisterFileType;
    signal c_in : CrFileToDecode2Type := (read_cr_data => x"00000000");
    signal c_out : Decode2ToCrFileType;

begin
    decode1_0 : entity work.decode1
        port map (
            clk => clk,
            rst => rst,
            stall_in => stall_out,
            flush_in => flush_in,
            f_in => f_in,
            d_out => d_in
        );

    decode2_0 : entity work.decode2
        port map (
            clk => clk,
            rst => rst,
            complete_in => complete_in,
            stall_out => stall_out,
            stopped_out => stopped_out,
            flush_in => flush_in,
            d_in => d_in,
            e_out => e_out,
            m_out => m_out,
            d_out => div_out,
            l_out => l_out,
            r_in => r_in,
            r_out => r_out,
            c_in => c_in,
            c_out => c_out
        );

    stimulus : process
        variable independent_issued : boolean := false;
        variable dependent_stalled : boolean := false;
    begin
        f_in <= Fetch2ToDecode1Init;
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        rst <= '0';
        wait for 1 ns;

        f_in.valid <= '1';
        f_in.stop_mark <= '0';
        f_in.nia <= x"0000000000000100";
        f_in.insn <= x"7c222214";
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        f_in.valid <= '0';
        wait for 1 ns;

        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        wait for 1 ns;

        if e_out.valid = '1' then
            independent_issued := true;
        end if;

        if not independent_issued then
            report "HWE_GPR_HAZARD_TARGET_FAIL: independent add was serialized"
                severity failure;
        end if;

        f_in.valid <= '1';
        f_in.nia <= x"0000000000000104";
        f_in.insn <= x"7cc12850";
        wait for 1 ns;
        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        f_in.valid <= '0';
        wait for 1 ns;

        if d_in.valid = '1' and
           d_in.insn = x"7cc12850" and
           stall_out = '1' then
            dependent_stalled := true;
        end if;

        clk <= '1';
        wait for 1 ns;
        clk <= '0';
        wait for 1 ns;

        if not dependent_stalled then
            report "HWE_GPR_HAZARD_TARGET_FAIL: dependent add was not stalled"
                severity failure;
        end if;

        report "HWE_GPR_HAZARD_TARGET_PASS";
        std.env.finish;
    end process;
end architecture behaviour;
VHDL

cp "$workdir/hwe_gpr_issue_tb.vhdl" hwe_gpr_issue_tb.vhdl
ghdl -a --std=08 hwe_gpr_issue_tb.vhdl
ghdl -e --std=08 hwe_gpr_issue_tb
./hwe_gpr_issue_tb --assert-level=error
