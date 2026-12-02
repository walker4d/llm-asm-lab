#!/usr/bin/env bash
# Scan an ELF for instructions newer than SSE2 (VEX/AVX/FMA/F16C, SSE3+, BMI, …).
# Used for the Rust kernel (the assembly path uses the repo's
#   python3 scripts/check_isa.py --profile sse2
# which this script approximates when that tree is not present).
#
# usage: isa_check_sse2.sh <elf> [<elf> ...]
# exit 0 if clean, 1 if any denied form is found, 2 on usage/tool errors.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <elf> [<elf> ...]" >&2
  exit 2
fi
command -v objdump >/dev/null || { echo "objdump not found (install binutils)" >&2; exit 2; }

# Mnemonic deny list aligned with scripts/check_isa.py --profile sse2:
# any VEX/EVEX form (v*), XSAVE family, SSE3+, SSSE3, SSE4, popcnt, BMI, …
# (bad) encodings from decoding an ELF32 Multiboot stub as x86-64 are ignored.
DENY='^(v[a-z0-9]+|xgetbv|xsetbv|xsave[a-z]*|xrstor[a-z]*|haddp[sd]|hsubp[sd]|addsubp[sd]|movddup|movshdup|movsldup|lddqu|fisttp|monitor|mwait|pshufb|phadd[a-z]*|phsub[a-z]*|pmaddubsw|pmulhrsw|psign[a-z]*|pabs[bwd]|palignr|blendp[sd]|blendvp[sd]|pblend[a-z]*|round[ps][sd]|pmovsx[a-z]*|pmovzx[a-z]*|pminsb|pminuw|pminud|pminsd|pmaxsb|pmaxuw|pmaxud|pmaxsd|pextr[bdq]|pinsr[bdq]|ptest|pcmpeqq|pcmpgtq|pmulld|pmuldq|packusdw|dpp[sd]|insertps|extractps|movntdqa|popcnt|crc32|pcmp[ei]str[a-z]*|mpsadbw|phminposuw|andn|bextr|blsi|blsmsk|blsr|bzhi|tzcnt|lzcnt|mulx|rorx|sarx|shlx|shrx|adcx|adox|pdep|pext|movbe|rdrand|rdseed|rdfsbase|rdgsbase|wrfsbase|wrgsbase|invpcid|clflushopt|clwb)$'
PREFIXES='^(lock|rep|repz|repnz|bnd|notrack|data16|cs|ds|es|ss|fs|gs)$'

found=0
for elf in "$@"; do
  [[ -r "$elf" ]] || { echo "not readable: $elf" >&2; exit 2; }
  # Multiboot kernels are often an ELF32 wrapper around 64-bit long-mode code.
  fmt=$(objdump -f "$elf" 2>/dev/null || true)
  arch=()
  if grep -qi 'elf32' <<<"$fmt"; then
    arch=(-m i386:x86-64)
  fi
  echo "[isa-check] scanning $elf (sse2 deny-list, objdump -d -M intel ${arch[*]:-})"
  # Don't use pipefail against objdump's occasional non-zero on wrapped ELF.
  mapfile -t lines < <(objdump -d -M intel "${arch[@]}" --no-show-raw-insn "$elf" 2>/dev/null || true)
  count=0
  bad=()
  for line in "${lines[@]}"; do
    # "  401000:	mov    rax,rbx"
    [[ "$line" =~ ^[[:space:]]*[0-9a-f]+:[[:space:]]+(.*)$ ]] || continue
    rest="${BASH_REMATCH[1]}"
    read -r mnem extra <<<"$rest" || true
    [[ -n "${mnem:-}" ]] || continue
    while [[ "$mnem" =~ $PREFIXES && -n "${extra:-}" ]]; do
      read -r mnem extra <<<"$extra" || true
    done
    [[ "$mnem" == "(bad)" ]] && continue
    count=$((count + 1))
    shopt -s nocasematch
    if [[ "$mnem" =~ $DENY ]]; then
      bad+=("$line")
    fi
    shopt -u nocasematch
  done
  if [[ ${#bad[@]} -gt 0 ]]; then
    echo "[isa-check] FAIL $elf: ${#bad[@]} instruction(s) beyond SSE2 (${count} decoded)"
    printf '  %s\n' "${bad[@]}"
    found=1
  else
    echo "[isa-check] OK $elf: ${count} instructions, 0 beyond SSE2"
  fi
done
exit "$found"
