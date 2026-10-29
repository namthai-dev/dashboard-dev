# Fixed place-and-route flow for the dashboard's PnR stage.
#
# This script is the only flow executed by the worker: users cannot supply
# their own Tcl. It reads a synthesized netlist and writes a DEF and GDS.
#
# Inputs (relative to the working directory):
#   build/netlist.v      synthesized Verilog netlist
#   build/top.txt        top module name
#   build/constraints.sdc timing constraints
# Outputs:
#   build/pnr.def, build/pnr.gds
#
# Environment:
#   PDK_ROOT  root of the installed Sky130 PDK

set pdk_root $::env(PDK_ROOT)
set top [string trim [read [open "build/top.txt" r]]]

set tech_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef"
set cell_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef"
set cell_gds "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds"
set liberty "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"

read_lef $tech_lef
read_lef $cell_lef
read_gds $cell_gds
read_liberty $liberty
read_verilog build/netlist.v
link_design $top
read_sdc build/constraints.sdc

initialize_floorplan -utilization 30 -aspect_ratio 1.0 -core_space 2.0
place_pins -hor_layers met3 -ver_layers met2
global_placement -density 0.6
detailed_placement
clock_tree_synthesis -buf_list {sky130_fd_sc_hd__clkbuf_4}
global_route
detailed_route
report_design_area
report_checks -path_delay max -group_count 1000 -digits 3

write_def build/pnr.def
write_gds build/pnr.gds
