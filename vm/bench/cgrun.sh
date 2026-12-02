#!/usr/bin/env bash
# usage: cgrun.sh <memory.max e.g. 1G> <meta_out_file> -- cmd args...
# Runs cmd (as user box) inside a fresh cgroup v2 with memory.max=<cap>, swap 0.
# Writes memory.peak (bytes), oom_kill count, cmd exit code to <meta_out_file> (key=value lines).
CAP=$1; META=$2; shift 3; rm -f "$META"
CG=${LLMBENCH_CG:-llmbench-$$-$RANDOM}
sudo -n sh -c '
CG=/sys/fs/cgroup/$1; CAP=$2; META=$3; shift 3
mkdir "$CG" || exit 99
echo "$CAP" > "$CG/memory.max"; echo 0 > "$CG/memory.swap.max"
sh -c "echo \$\$ > $CG/cgroup.procs; exec setpriv --reuid=1000 --regid=1000 --clear-groups \"\$@\"" sh "$@"
rc=$?
{ echo "peak_bytes=$(cat $CG/memory.peak)"; echo "oom_kill=$(awk "/^oom_kill /{print \$2}" $CG/memory.events)"; echo "rc=$rc"; echo "cap=$CAP"; } > "$META"
chown 1000 "$META"; rmdir "$CG"; exit $rc
' sh "$CG" "$CAP" "$META" "$@"
