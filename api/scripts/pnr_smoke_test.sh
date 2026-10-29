#!/bin/sh
# Smoke test for the PnR toolchain image: synthesize a tiny design, run the
# fixed OpenROAD flow, and require DEF and GDS outputs plus a non-empty log.
set -eu

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

export PDK_ROOT="${PDK_ROOT:-/opt/pdk}"
LIBERTY="$PDK_ROOT/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
if [ ! -f "$LIBERTY" ]; then
    echo "missing Liberty file: $LIBERTY" >&2
    exit 1
fi

mkdir -p "$WORKDIR/build"

cat > "$WORKDIR/design.v" <<'EOF'
module smoke(input clk, input a, output y);
  wire n;
  sky130_fd_sc_hd__inv_1 u1 (.A(a), .Y(n), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
  sky130_fd_sc_hd__inv_1 u2 (.A(n), .Y(y), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
  sky130_fd_sc_hd__dfxtp_1 ff (.CLK(clk), .D(y), .Q(), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
endmodule
EOF

printf 'smoke\n' > "$WORKDIR/build/top.txt"
printf 'create_clock -name clk -period 10 [get_ports clk]\n' > "$WORKDIR/build/constraints.sdc"

yosys -p "read_verilog -sv $WORKDIR/design.v; synth -top smoke; write_verilog -noattr $WORKDIR/build/netlist.v"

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
