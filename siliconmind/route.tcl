set platform $::env(SM_PLATFORM)
read_lef [file join $platform NangateOpenCellLibrary.tech.lef]
read_lef [file join $platform NangateOpenCellLibrary.macro.lef]
read_liberty [file join $platform NangateOpenCellLibrary_typical.lib]
read_verilog chip.v
link_design chip
read_sdc constraints.sdc
source geometry.tcl
initialize_floorplan -die_area $die -core_area $core -site FreePDK45_38x28_10R_NP_162NW_34O
source [file join $platform make_tracks.tcl]
source [file join $platform setRC.tcl]
set_routing_layers -signal metal2-metal10 -clock metal4-metal10
source pins.tcl
set block [ord::get_db_block]
if {[$block getDbUnitsPerMicron] != 2000} {error "Expected Nangate45 DBU"}
set f [open origins.txt r]
set count 0
while {[gets $f line] >= 0} {
    lassign $line name x y
    set inst [$block findInst $name]
    $inst setLocation $x $y
    $inst setPlacementStatus PLACED
    incr count
}
close $f
if {$count != [llength [$block getInsts]]} {error "Cell count mismatch"}
detailed_placement
check_placement -verbose
write_def legal.def
estimate_parasitics -placement
if {$::env(SM_PHASE) eq "estimate"} {
    report_checks -path_delay max -group_path_count 20 -fields {net} -digits 5 > critical.rpt
    exit
}
clock_tree_synthesis -root_buf CLKBUF_X3 -buf_list {CLKBUF_X1 CLKBUF_X2 CLKBUF_X3}
detailed_placement
check_placement -verbose
set_propagated_clock [all_clocks]
if {$::env(SM_PHASE) in {repair global_repair}} {
    estimate_parasitics -placement
    if {$::env(SM_PHASE) eq "global_repair"} {
        repair_timing -setup -max_iterations 30 -skip_last_gasp
        repair_timing -hold -allow_setup_violations -max_buffer_percent 60
    } else {
        repair_timing -setup
        repair_timing -hold -allow_setup_violations
    }
    detailed_placement
    check_placement -verbose
}
if {$::env(SM_PHASE) eq "global_repair"} {
    global_route -guide_file route.guide -verbose -allow_congestion -congestion_iterations 5
    estimate_parasitics -global_routing
    write_def global.def
    report_wire_length -global_route -summary
} else {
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
}
check_setup -verbose
report_checks -path_delay max -format full_clock_expanded -digits 5 > setup.rpt
report_checks -path_delay min -format full_clock_expanded -digits 5 > hold.rpt
report_worst_slack -max -digits 7
report_tns -max -digits 7
report_worst_slack -min -digits 7
report_tns -min -digits 7
puts "SM_COMPLETE"
