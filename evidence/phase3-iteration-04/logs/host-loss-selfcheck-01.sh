set -u
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
cd /home/ubuntu/datafarm-i04-regression-b4bc462-exact
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
export PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1
unset GIT_DIR GIT_WORK_TREE
printf 'BOUNDED_CPU_TIMEOUT_REGRESSION_NO_SIMULATION\n'
"$P" -m pytest tests/test_cap_self_check.py -q --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-host-loss-selfcheck-01.xml"
s=$?; printf 'SELF_CHECK_EXIT=%s\n' "$s";exit "$s"