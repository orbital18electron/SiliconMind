#!/bin/sh
# Run from the checkout with yowasp-yosys and the v0.8 platform installed.
set -eu
revision=58539b81d9c622a6b55a4cabde5d6b1288b9fe1e
source_url="https://raw.githubusercontent.com/zeroasiccorp/logikbench/$revision/logikbench/benchmarks/iscas89"
mkdir -p runs/v097-input
cd runs/v097-input
lib=../orfs/NangateOpenCellLibrary_typical.lib
test -r "$lib"
for top in s35932 s38417 s38584; do
    if ! test -f "$top.v"; then
        curl -fsSL "$source_url/$top/rtl/$top.v" -o "$top.v.tmp"
        mv "$top.v.tmp" "$top.v"
    fi
done
shasum -a 256 -c - <<'HASHES'
5bd847d336b711827a299a122f4861c45369f2a9d6864e86c5ab713a9bd389dd  s35932.v
9322553a4f7392da5b21e7fa84d74b94592be381d0ead7fb963a481ff4f346b2  s38417.v
a75f6287d645591aef20b8e54249b9b8a77de7ab6af2d01a87aa29e7254f0a20  s38584.v
HASHES
for top in s35932 s38417 s38584; do
    yowasp-yosys -p "read_verilog $top.v; hierarchy -top $top; cd $top; rename CK clk; cd ..; \
synth -flatten -top $top -noabc; dfflibmap -liberty $lib; abc -liberty $lib; \
clean -purge; insbuf -buf BUF_X1 A Z; clean; hilomap -hicell LOGIC1_X1 Z -locell LOGIC0_X1 Z; \
write_json -noscopeinfo $top.json" >"$top.log"
done
