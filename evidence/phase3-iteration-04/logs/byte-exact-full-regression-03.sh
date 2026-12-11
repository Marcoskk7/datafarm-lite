set -eu
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-b4bc462-exact'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
test ! -e "$S"
mkdir "$S"
tar -xf "$R/runtime/regression-source-b4bc462-exact.tar" -C "$S"
cd "$S"
git init -q
git config core.autocrlf false
git config user.name 'DataFarm regression snapshot'
git config user.email 'snapshot@invalid.local'
git add -A
git add -f evidence/phase3-iteration-04/logs
git commit -qm 'Byte-exact test archive of b4bc4627e04a6ce8aa36f97040af51d074a0a949'
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
printf 'SOURCE_ARCHIVE_COMMIT=b4bc4627e04a6ce8aa36f97040af51d074a0a949\n'
"$P" tools/lint_standing_rules.py
"$P" -c 'from importlinter.cli import lint_imports_command; lint_imports_command()'
"$P" tools/audit_instruction_layers.py
set +e
"$P" -m pytest -q tests --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-byte-exact-full-regression-03.xml"
s=$?; printf 'FULL_SUITE_EXIT=%s\n' "$s"; exit "$s"