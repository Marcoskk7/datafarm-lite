set -u
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-1e83fde'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
cd "$S"
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
"$P" -m pytest tests/test_agent_instructions.py tests/test_task_inputs.py tests/test_pipeline_phases.py tests/test_task_cost_budget.py -q --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-fixed-source-wide-regression-05.xml"
a=$?; printf 'WIDE_EXIT=%s\n' "$a"
make lint PYTHON="$P"
b=$?; printf 'LINT_EXIT=%s\n' "$b"
make audit PYTHON="$P"
c=$?; printf 'AUDIT_EXIT=%s\n' "$c"
exit $((a || b || c))