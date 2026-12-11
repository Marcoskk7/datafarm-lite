set -u
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-b4bc462-exact'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
cd "$S"
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
printf '%s\n' "$$" > "$R/logs/full-regression05-supervisor.pid"
printf 'SOURCE_ARCHIVE_COMMIT=b4bc4627e04a6ce8aa36f97040af51d074a0a949\n'
printf 'DETACHED_SINGLE_FULL_SUITE_NO_OTHER_HEAVY_JOBS\n'
date -u
free -h
git diff --exit-code || exit 3
timeout --signal=TERM --kill-after=10s 900s "$P" -m pytest -q tests --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-byte-exact-full-regression-05.xml"
s=$?
printf 'FULL_SUITE_EXIT=%s\n' "$s"
printf '%s\n' "$s" > "$R/logs/full-regression05.exit"
exit "$s"