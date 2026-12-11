set -eu
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
# Confirm previous suite processes ended before launching one recovery.
if ps -eo args | grep '[p]ython -m pytest -q tests --tb=short' ; then exit 3; fi
test ! -f "$R/logs/full-regression05-supervisor.pid"
nohup bash "$R/runtime/byte-exact-full-regression-05.sh" > "$R/logs/i04-byte-exact-full-regression-05.log" 2>&1 < /dev/null &
printf 'DETACHED_PID=%s\n' "$!"
sleep 2
cat "$R/logs/full-regression05-supervisor.pid"
ps -eo pid,ppid,stat,rss,etime,args | grep -E '[p]ython -m pytest -q tests|[b]ash .*/byte-exact-full-regression-05.sh'
tail -4 "$R/logs/i04-byte-exact-full-regression-05.log"