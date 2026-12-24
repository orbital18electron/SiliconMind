#!/bin/sh
# Run from the checkout with yowasp-yosys and the v0.8 platform installed.
set -eu
revision=58539b81d9c622a6b55a4cabde5d6b1288b9fe1e
source_url="https://raw.githubusercontent.com/zeroasiccorp/logikbench/$revision/logikbench/benchmarks/iscas89"
case ${1:-v097} in
    v097) suite=v097; tops="s35932 s38417 s38584" ;;
    v098) suite=v098; tops="s5378 s9234 s13207 s15850" ;;
    *) echo 'Expected v097 or v098' >&2; exit 1 ;;
esac
mkdir -p "runs/$suite-input"
cd "runs/$suite-input"
lib=../orfs/NangateOpenCellLibrary_typical.lib
test -r "$lib"
for top in $tops; do
    if ! test -f "$top.v"; then
        curl -fsSL "$source_url/$top/rtl/$top.v" -o "$top.v.tmp"
        mv "$top.v.tmp" "$top.v"
    fi
done
if test "$suite" = v098; then
shasum -a 256 -c - <<'HASHES'
5e4b9aac5f4cb69af087a1858c7998cb572e60aaefb69949e36f84d9476e696a  s13207.v
d98ac85c0719d7fb1651f8181cd36e22beabf8ccc99a8cbf2d2a62fc71e76e41  s15850.v
8aa13b595f8674ff9934295439c49b36ff32d528e003180c5a227149db7b8324  s5378.v
39b1ecdcdfac22d8319030a53ac9546538f8a7c7224ac38e27e4df9483e9193f  s9234.v
HASHES
else
shasum -a 256 -c - <<'HASHES'
5bd847d336b711827a299a122f4861c45369f2a9d6864e86c5ab713a9bd389dd  s35932.v
9322553a4f7392da5b21e7fa84d74b94592be381d0ead7fb963a481ff4f346b2  s38417.v
a75f6287d645591aef20b8e54249b9b8a77de7ab6af2d01a87aa29e7254f0a20  s38584.v
HASHES
fi
for top in $tops; do
    yowasp-yosys -p "read_verilog $top.v; hierarchy -top $top; cd $top; rename CK clk; cd ..; \
synth -flatten -top $top -noabc; dfflibmap -liberty $lib; abc -liberty $lib; \
clean -purge; insbuf -buf BUF_X1 A Z; clean; hilomap -hicell LOGIC1_X1 Z -locell LOGIC0_X1 Z; \
write_json -noscopeinfo $top.json" >"$top.log"
done
