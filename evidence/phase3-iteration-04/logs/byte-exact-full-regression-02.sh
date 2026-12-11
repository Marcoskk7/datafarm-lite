set -u
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-1e83fde-exact'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
cd "$S"
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
printf 'SOURCE_ARCHIVE_COMMIT=1e83fde575b6340b0ca60577dcf883ff12a4971d\n'
"$P" -m pytest -q tests --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-byte-exact-full-regression-02.xml"
s=$?; printf 'FULL_SUITE_EXIT=%s\n' "$s"; exit "$s"