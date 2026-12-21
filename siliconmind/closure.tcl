# Resume from the v0.9.1 post-CTS global DEF. Preserve the original constraints.
set platform $::env(SM_PLATFORM)
read_lef [file join $platform NangateOpenCellLibrary.tech.lef]
read_lef [file join $platform NangateOpenCellLibrary.macro.lef]
read_liberty [file join $platform NangateOpenCellLibrary_typical.lib]
read_def ../global.def
read_sdc ../constraints.sdc
source [file join $platform setRC.tcl]
set_routing_layers -signal metal2-metal10 -clock metal4-metal10
set_propagated_clock [all_clocks]
global_route -verbose -congestion_iterations 5 -allow_congestion
estimate_parasitics -global_routing
puts SM_BEFORE
report_worst_slack -max -digits 7
report_worst_slack -min -digits 7
puts SM_REPAIR
global_route -start_incremental
repair_timing -setup -setup_margin $::env(SM_SETUP_MARGIN) -max_iterations 20 -skip_last_gasp
repair_timing -hold -hold_margin 0.020 -allow_setup_violations -max_buffer_percent 60
detailed_placement
check_placement -verbose
global_route -end_incremental -allow_congestion -congestion_iterations 5 -verbose
estimate_parasitics -global_routing
write_def global.def
report_wire_length -global_route -summary
report_checks -path_delay max -format full_clock_expanded -digits 5 > setup.rpt
report_checks -path_delay min -format full_clock_expanded -digits 5 > hold.rpt
report_worst_slack -max -digits 7
report_worst_slack -min -digits 7
report_tns -max -digits 7
report_tns -min -digits 7
puts SM_COMPLETE
