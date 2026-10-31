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
set orfs $::env(ORFS_HOME)
set top [string trim [read [open "build/top.txt" r]]]

set tech_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef"
set cell_lef "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef"
set cell_gds "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds"
set liberty "$pdk_root/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"

read_lef $tech_lef
read_lef $cell_lef
read_liberty $liberty
read_verilog build/netlist.v
link_design $top
read_sdc build/constraints.sdc

initialize_floorplan -utilization 30 -aspect_ratio 1.0 -core_space 2.0 -site unithd
# Pins and routers need routing tracks; the platform script creates them.
source "$orfs/flow/platforms/sky130hd/make_tracks.tcl"
place_pins -hor_layers met3 -ver_layers met2
global_placement -density 0.6
detailed_placement
clock_tree_synthesis -buf_list {sky130_fd_sc_hd__clkbuf_4}
global_route
detailed_route
report_design_area
report_checks -path_delay max -group_count 1000 -digits 3

write_def build/pnr.def

# The pinned OpenROAD build has no GDS writer, so merge the routed DEF with the
# standard-cell GDS through KLayout, following the ORFS flow.
set klayout_tech build/klayout.lyt
exec python3 "$orfs/flow/util/generate_klayout_tech.py" \
    --template "$orfs/flow/platforms/sky130hd/sky130hd.lyt" \
    --output $klayout_tech \
    --lef-files $tech_lef $cell_lef
exec klayout -zz -rd design_name=$top \
    -rd in_def=build/pnr.def \
    -rd in_files=$cell_gds \
    -rd out_file=build/pnr.gds \
    -rd tech_file=$klayout_tech \
    -rd layer_map= \
    -rd seal_file= \
    -r "$orfs/flow/util/def2stream.py"
