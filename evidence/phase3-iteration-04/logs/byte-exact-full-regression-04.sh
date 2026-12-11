set -eu
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-b4bc462-exact'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
cd "$S"
# Resume only after both original handles were actually absent; no concurrent heavy validator.
test ! -e /proc/1106
test ! -e /proc/1027
pgrep -af 'python.*native-historical-full-validator|python.*pytest -q tests' && exit 3
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
printf 'SOURCE_ARCHIVE_COMMIT=b4bc4627e04a6ce8aa36f97040af51d074a0a949\n'
printf 'SEQUENTIAL_RECHECK_AFTER_VERIFIED_ORIGINAL_PROCESS_LOSS\n'
free -h
git diff --exit-code
set +e
timeout --signal=TERM --kill-after=10s 900s "$P" -m pytest -q tests --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-byte-exact-full-regression-04.xml"
s=$?; printf 'FULL_SUITE_EXIT=%s\n' "$s"; exit "$s"