# Resume from the v0.9.1 post-CTS global DEF. Preserve the original constraints.
set platform $::env(SM_PLATFORM)
read_lef [file join $platform NangateOpenCellLibrary.tech.lef]
read_lef [file join $platform NangateOpenCellLibrary.macro.lef]
read_liberty [file join $platform NangateOpenCellLibrary_typical.lib]
read_def ../closed/global.def
read_sdc ../constraints.sdc
source [file join $platform setRC.tcl]
set_routing_layers -signal metal2-metal10 -clock metal4-metal10
set_propagated_clock [all_clocks]
global_route -guide_file route.guide -verbose
detailed_route -output_drc drc.rpt -or_seed 42
if {![design_is_routed -verbose]} {error "Incomplete signal routing"}
write_def routed.def
report_wire_length -detailed_route -summary
set_extraction_rules_file [file join $platform rcx_patterns.rules]
extract_parasitics
write_spef routed.spef
read_spef routed.spef
report_parasitic_annotation -report_unannotated
check_setup -verbose
report_checks -path_delay max -format full_clock_expanded -digits 5 > setup.rpt
report_checks -path_delay min -format full_clock_expanded -digits 5 > hold.rpt
report_worst_slack -max -digits 7
report_tns -max -digits 7
report_worst_slack -min -digits 7
report_tns -min -digits 7
puts "SM_COMPLETE"
