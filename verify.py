"""Run on an idle machine with ports 8787 and 8792 free."""
import os, subprocess, sys
from pathlib import Path
env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
for script in ('test_reconnect.py','test_legacy_tab.py','test_database_mode.py','test_upgrade.py','test_challenge_report.py','test_model_budget.py','test_protocol_report.py','test_recovery_disable.py','test_recovery_rotation.py','test_profile_edit.py','test_stage_report.py','test_trial_restart.py','test_worker_restart.py','test_continuity.py','test_waiting.py','test_pass_mode.py','test_preflight.py','test_model_id.py','test_marker.py','test_conflict.py','test_integrity.py','test_cancel_model.py','test_deadline.py','test_challenge.py','test_pass_order.py','test_chat_pass.py','test_delivery.py','test_pass_trial.py','test_activity.py','test_backup.py','test_launcher.py','test_guard.py','test_readiness.py','test_enrollment.py','test_login.py','test_expiry.py','test_pass.py','test_review.py','test_trial.py','test_signout.py','test_recovery.py','test_local_check.py','test_storage.py','test_provider.py','test_arena.py','test_model.py','test_pause.py','test_worker.py','test.py','test_launch.py','test_bridge.py','trio.py','trio.py --seven','demo.py'):
    print('Testing',script,flush=True)
    subprocess.run([sys.executable,*script.split()],cwd=Path(__file__).parent,env=env,check=True,timeout=90)
print('All fifty-four checks passed')
