#!/bin/sh
# Smoke test for the PnR toolchain image: synthesize a tiny design, run the
# fixed OpenROAD flow, and require DEF and GDS outputs plus a non-empty log.
set -eu

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

export PDK_ROOT="${PDK_ROOT:-/opt/pdk}"
# The amd64 ORFS build runs under emulation on arm64 hosts, where LLVM libomp's
# CPU-affinity detection asserts.
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export KMP_AFFINITY=disabled
LIBERTY="$PDK_ROOT/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
if [ ! -f "$LIBERTY" ]; then
    echo "missing Liberty file: $LIBERTY" >&2
    exit 1
fi

mkdir -p "$WORKDIR/build"

cat > "$WORKDIR/design.v" <<'EOF'
module smoke(input clk, input a, output reg y);
  reg n;
  always @(*) n = ~a;
  always @(posedge clk) y <= ~n;
endmodule
EOF

printf 'smoke\n' > "$WORKDIR/build/top.txt"
printf 'create_clock -name clk -period 10 [get_ports clk]\n' > "$WORKDIR/build/constraints.sdc"

# Map flip-flops and combinational logic to the Sky130 cells; OpenROAD cannot
# read Yosys's generic internal cells.
yosys -p "read_verilog -sv $WORKDIR/design.v; synth -top smoke; \
dfflibmap -liberty $LIBERTY; abc -liberty $LIBERTY; \
write_verilog -noattr $WORKDIR/build/netlist.v"

cd "$WORKDIR"
if ! openroad -exit /usr/local/share/pnr/flow.tcl > "$WORKDIR/build/flow.log" 2>&1; then
    cat "$WORKDIR/build/flow.log" >&2
    echo "OpenROAD smoke flow failed" >&2
    exit 1
fi

for output in "$WORKDIR/build/pnr.def" "$WORKDIR/build/pnr.gds"; do
    if [ ! -s "$output" ]; then
        cat "$WORKDIR/build/flow.log" >&2
        echo "missing or empty output: $output" >&2
        exit 1
    fi
done

if [ ! -s "$WORKDIR/build/flow.log" ]; then
    echo "OpenROAD produced an empty log" >&2
    exit 1
fi

echo "PnR smoke test produced $(wc -c < "$WORKDIR/build/pnr.def") bytes of DEF"
echo "PnR smoke test produced $(wc -c < "$WORKDIR/build/pnr.gds") bytes of GDS"
