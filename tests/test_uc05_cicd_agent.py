import os
import tempfile
from pathlib import Path

from opspilot.policies import DEMO_APPROVAL_TOKEN
from opspilot.repository import Repository
from opspilot.seed import reseed
from opspilot.uc05_cicd_agent import analyze_pipeline_failure


def setup_env(tmp_path: Path):
    db_path = tmp_path / 'opspilot_uc05.sqlite3'
    os.environ['OPSPILOT_DB_PATH'] = str(db_path)
    reseed()
    return db_path


def test_uc05_dry_run_is_structured_and_audited(tmp_path):
    setup_env(tmp_path)

    result = analyze_pipeline_failure(
        run_id='RUN-1842',
        request_id='uc05-dry-run',
        approval_token=None,
        dry_run=True,
    )

    assert result.status == 'dry_run_only'
    assert result.use_case_id == 'UC05'
    assert result.evidence
    assert any('dry_run' in item.lower() for item in result.proposed_actions)

    audit = Repository().list_audit()
    assert any(a['action'] == 'quarantine_test' and a['dry_run'] == 1 for a in audit)


def test_uc05_blocks_without_approval(tmp_path):
    setup_env(tmp_path)

    result = analyze_pipeline_failure(
        run_id='RUN-1842',
        request_id='uc05-blocked',
        approval_token=None,
        dry_run=False,
    )

    assert result.status == 'blocked'
    assert result.requires_human is True
    assert 'approval' in ' '.join(result.limitations).lower()


def test_uc05_real_execution_requires_approval_token(tmp_path):
    setup_env(tmp_path)

    result = analyze_pipeline_failure(
        run_id='RUN-1842',
        request_id='uc05-approved',
        approval_token=DEMO_APPROVAL_TOKEN,
        dry_run=False,
    )

    assert result.status == 'completed'
    assert result.actions_executed
    assert Repository().list_audit()
