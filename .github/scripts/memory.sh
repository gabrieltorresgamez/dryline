# The app stayed within its 2 GB (QR26). Adds the numbers to the results in $1, and shows them on the page of the run.
set -eo pipefail
test "$(docker inspect --format '{{.State.Health.Status}}' dryline)" = healthy
test "$(docker inspect --format '{{.State.OOMKilled}} {{.State.Running}} {{.RestartCount}}' dryline)" = "false true 0"
docker exec dryline sh -c 'cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.swap.max /sys/fs/cgroup/memory.events; grep -E "^(anon|file) " /sys/fs/cgroup/memory.stat; grep -E "VmHWM|RssAnon" /proc/1/status' | tee --append "$1"
grep -qx "oom_kill 0" "$1"
test "$(awk '$1 == "file" { print $2 }' "$1")" -gt 100000000 # The map counts.
{ echo '```'; cat "$1"; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
