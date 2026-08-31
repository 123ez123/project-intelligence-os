from app.core.enums import PolicyAction, SecurityDecision
from app.db.models import ProjectScreening
from app.test_lab.policy import StaticSource, assess_security
from app.test_lab.service import test_priority_score as calculate_test_priority


def source(path: str, content: str | None) -> StaticSource:
    return StaticSource(
        path=path,
        source_url=f"https://github.com/example/repo/blob/sha/{path}",
        content=content,
    )


def test_safe_static_sources_are_only_eligible_for_next_evaluation():
    result = assess_security(
        [source("Dockerfile", "FROM python:3.12-slim\nUSER 10001")],
        tree_truncated=False,
        inspected_file_count=1,
    )

    assert result.decision == SecurityDecision.ELIGIBLE_FOR_L2
    assert "不等于代码安全" in result.conclusion
    assert result.findings == []


def test_privileged_container_and_docker_socket_are_blocked():
    result = assess_security(
        [source("compose.yml", "privileged: true\n- /var/run/docker.sock:/var/run/docker.sock")],
        tree_truncated=False,
        inspected_file_count=1,
    )

    assert result.decision == SecurityDecision.BLOCKED
    assert {finding.code for finding in result.findings} == {
        "PRIVILEGED_CONTAINER",
        "DOCKER_SOCKET_ACCESS",
    }
    assert all(finding.action == PolicyAction.BLOCK for finding in result.findings)


def test_private_key_requirement_needs_approval_and_redacts_value():
    result = assess_security(
        [source("README.md", "export OPENAI_API_KEY=sk-do-not-store")],
        tree_truncated=False,
        inspected_file_count=1,
    )

    assert result.decision == SecurityDecision.APPROVAL_REQUIRED
    finding = result.findings[0]
    assert finding.code == "PRIVATE_CREDENTIAL_REQUIRED"
    assert "sk-do-not-store" not in (finding.evidence_excerpt or "")
    assert "<redacted>" in (finding.evidence_excerpt or "")


def test_truncated_tree_never_auto_passes():
    result = assess_security([], tree_truncated=True, inspected_file_count=0)
    assert result.decision == SecurityDecision.INSUFFICIENT_EVIDENCE


def test_sensitive_file_path_needs_approval_without_assuming_real_secret():
    result = assess_security(
        [source("config/id_rsa", None)],
        tree_truncated=False,
        inspected_file_count=1,
    )
    assert result.decision == SecurityDecision.APPROVAL_REQUIRED
    assert result.findings[0].evidence_excerpt is None


def test_priority_uses_confirmed_weights_but_does_not_change_security_decision():
    screening = ProjectScreening(
        project_id="project",
        job_id="job",
        prompt_version="v1",
        provider="fake",
        is_relevant=True,
        categories=[],
        novelty_score=50,
        practicality_score=60,
        trend_score=70,
        personal_relevance_score=80,
        content_potential_score=90,
        test_worthiness_score=100,
        decision="RESEARCH",
        reason="fixture",
        raw_output={},
    )
    assert calculate_test_priority(screening) == 73.5
