#!/bin/sh
# Smoke test for the STA toolchain image: build a tiny netlist against the
# Sky130 Liberty and confirm OpenSTA reports a timing path.
set -eu

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

LIBERTY="/opt/pdk/sky130/sky130_fd_sc_hd__tt_025C_1v80.lib"
if [ ! -f "$LIBERTY" ]; then
    echo "missing Liberty file: $LIBERTY" >&2
    exit 1
fi

cat > "$WORKDIR/netlist.v" <<'EOF'
module smoke(input clk, input a, output y);
  wire n;
  sky130_fd_sc_hd__inv_1 u1 (.A(a), .Y(n), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
  sky130_fd_sc_hd__inv_1 u2 (.A(n), .Y(y), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
  sky130_fd_sc_hd__dfxtp_1 ff (.CLK(clk), .D(y), .Q(), .VGND(1'b0), .VPWR(1'b1), .VPB(1'b1), .VNB(1'b0));
endmodule
EOF

cat > "$WORKDIR/smoke.tcl" <<EOF
read_liberty $LIBERTY
read_verilog $WORKDIR/netlist.v
link_design smoke
create_clock -name clk -period 10 [get_ports clk]
# Without an input delay the path from input port a is unconstrained and
# OpenSTA has no timed path to report.
set_input_delay -clock clk 0 [get_ports a]
report_checks -path_delay max
EOF

if ! sta -no_init -exit "$WORKDIR/smoke.tcl" > "$WORKDIR/report.txt" 2>&1; then
    cat "$WORKDIR/report.txt" >&2
    echo "OpenSTA smoke test failed" >&2
    exit 1
fi

if ! grep -q "Startpoint" "$WORKDIR/report.txt"; then
    cat "$WORKDIR/report.txt" >&2
    echo "OpenSTA did not report a timing path" >&2
    exit 1
fi

grep -E "Startpoint|Endpoint|slack" "$WORKDIR/report.txt"
