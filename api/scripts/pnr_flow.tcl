# Fixed place-and-route flow for the dashboard's PnR stage.
#
# This script is the only flow executed by the worker: users cannot supply
# their own Tcl. It reads a synthesized netlist and writes a DEF and GDS.
#
# Environment:
#   PDK_ROOT  root of the installed Sky130 PDK
#   NETLIST   synthesized Verilog netlist
#   TOP       top module name
#   OUT_PREFIX prefix for the DEF and GDS outputs (for example build/counter)

set pdk_root $::env(PDK_ROOT)
set netlist $::env(NETLIST)
set top $::env(TOP)
set out_prefix $::env(OUT_PREFIX)

set tech_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef"
set cell_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef"
set cell_gds "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds"

read_lef $tech_lef
read_lef $cell_lef
read_gds $cell_gds
read_verilog $netlist
link_design $top

initialize_floorplan -utilization 30 -aspect_ratio 1.0 -core_space 2.0
place_pins -hor_layers met3 -ver_layers met2
global_placement -density 0.6
detailed_placement
clock_tree_synthesis -buf_list {sky130_fd_sc_hd__clkbuf_4}
global_route
detailed_route

write_def "${out_prefix}.def"
write_gds "${out_prefix}.gds"
