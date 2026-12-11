set -eu
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-1e83fde-exact'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
test ! -e "$S"
mkdir "$S"
tar -xf "$R/runtime/regression-source-1e83fde-exact.tar" -C "$S"
cd "$S"
git init -q
git config core.autocrlf false
git config user.name 'DataFarm regression snapshot'
git config user.email 'snapshot@invalid.local'
git add -A
git add -f evidence/phase3-iteration-04/logs
git commit -qm 'Byte-exact test archive of 1e83fde575b6340b0ca60577dcf883ff12a4971d'
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
"$P" tools/lint_standing_rules.py
"$P" -c 'from importlinter.cli import lint_imports_command; lint_imports_command()'
"$P" tools/audit_instruction_layers.py
"$P" -m pytest tests/test_agent_instructions.py tests/test_task_inputs.py tests/test_pipeline_phases.py tests/test_task_cost_budget.py -q --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-byte-exact-wide-regression-06.xml"