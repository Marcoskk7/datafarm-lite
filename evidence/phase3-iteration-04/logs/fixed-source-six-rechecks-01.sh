set -eu
R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality'
S='/home/ubuntu/datafarm-i04-regression-1e83fde'
P='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
test ! -e "$S"
mkdir "$S"
tar -xf "$R/runtime/regression-source-1e83fde.tar" -C "$S"
cd "$S"
git init -q
git config user.name 'DataFarm regression snapshot'
git config user.email 'snapshot@invalid.local'
git add -A
# Original ignored raw evidence logs belong to the archived commit.
git add -f evidence/phase3-iteration-04/logs
git commit -qm 'Test-only archive of 1e83fde575b6340b0ca60577dcf883ff12a4971d'
export PYTHONPATH="$S/src:$S/tests" PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl
unset GIT_DIR GIT_WORK_TREE
"$P" -c 'import sys,datafarm; print(sys.executable); print(datafarm.__file__)'
"$P" tools/pipeline_agent.py context --role orchestrator --output "$R/runtime/context-resume-01"
"$P" -m pytest tests/test_agent_instructions.py::test_unknown_task_and_input_mutation tests/test_pipeline_phases.py::test_pi_phase_is_priced_from_session_files_and_recorded tests/test_pipeline_phases.py::test_a_response_past_the_cap_is_marked tests/test_pipeline_phases.py::test_reused_session_is_flagged tests/test_pipeline_phases.py::test_review_execution_satisfies_the_delivery_verifier tests/test_pipeline_phases.py::test_codex_cap_applies_during_the_turn -q --tb=short -p no:cacheprovider --junitxml="$R/logs/i04-fixed-source-six-rechecks-01.xml"