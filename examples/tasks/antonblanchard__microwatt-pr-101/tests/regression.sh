#!/usr/bin/env bash
set -euo pipefail

repo_root="$PWD"
workdir="$(mktemp -d)"
testbench="hwe_decode_dispatch_tb.vhdl"
trap 'rm -f "$repo_root/$testbench"; rm -rf "$workdir"' EXIT

make -j1 core_tb

cat > "$workdir/hwe_decode_dispatch_tb.vhdl" <<'VHDL'
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.common.all;
use work.decode_types.all;

entity hwe_decode_dispatch_tb is
end entity hwe_decode_dispatch_tb;

architecture behaviour of hwe_decode_dispatch_tb is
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
        variable dispatched : boolean := false;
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

        if e_out.valid /= '1' then
            report "HWE_DECODE_DISPATCH_REGRESSION_FAIL: add was not dispatched"
                severity failure;
        elsif e_out.insn_type /= OP_ADD then
            report "HWE_DECODE_DISPATCH_REGRESSION_FAIL: add opcode mismatch"
                severity failure;
        elsif e_out.write_reg /= "00001" or
              e_out.read_reg1 /= "00010" or
              e_out.read_reg2 /= "00100" or
              e_out.read_data1 /= x"0000000000000011" or
              e_out.read_data2 /= x"0000000000000022" then
            report "HWE_DECODE_DISPATCH_REGRESSION_FAIL: register operand mismatch"
                severity failure;
        else
            dispatched := true;
        end if;

        if not dispatched then
            report "HWE_DECODE_DISPATCH_REGRESSION_FAIL: add was not dispatched"
                severity failure;
        end if;

        report "HWE_DECODE_DISPATCH_REGRESSION_PASS";
        std.env.finish;
    end process;
end architecture behaviour;
VHDL

cp "$workdir/hwe_decode_dispatch_tb.vhdl" hwe_decode_dispatch_tb.vhdl
ghdl -a --std=08 hwe_decode_dispatch_tb.vhdl
ghdl -e --std=08 hwe_decode_dispatch_tb
./hwe_decode_dispatch_tb --assert-level=error
