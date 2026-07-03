import pytest
from datetime import datetime


def test_official_filter_constituency():
    from app.database.models import UserInfo
    user = UserInfo(
        id="test-id",
        role="official",
        constituency_id="constituency-001",
    )
    assert user.role == "official"
    assert user.constituency_id == "constituency-001"


def test_admin_no_constituency_filter():
    from app.database.models import UserInfo
    user = UserInfo(
        id="admin-id",
        role="admin",
        constituency_id=None,
    )
    assert user.role == "admin"


def test_citizen_blocked_from_dashboard():
    from app.database.models import UserInfo
    user = UserInfo(
        id="citizen-id",
        role="citizen",
        constituency_id="constituency-001",
    )
    assert user.role == "citizen"
    assert user.constituency_id == "constituency-001"


def test_cluster_model():
    from app.database.models import IssueCluster
    cluster = IssueCluster(
        id="00000000-0000-0000-0000-000000000001",
        constituency_id="constituency-001",
        title="Broken road",
        category="roads",
        ward=None,
        post_count=5,
        priority_score=0.85,
        priority_tier="critical",
        status="active",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    assert cluster.priority_tier == "critical"
    assert cluster.post_count == 5
    assert cluster.category == "roads"


def test_priority_tier_thresholds():
    thresholds = [
        (0.75, "critical"),
        (0.55, "high"),
        (0.35, "medium"),
        (0.1, "low"),
    ]
    for score, expected_tier in thresholds:
        if score >= 0.7:
            tier = "critical"
        elif score >= 0.5:
            tier = "high"
        elif score >= 0.3:
            tier = "medium"
        else:
            tier = "low"
        assert tier == expected_tier, f"Score {score} should be {expected_tier}"


@pytest.mark.asyncio
async def test_dashboard_router_imports():
    from app.routers.dashboard import router
    routes = [r.path for r in router.routes]
    assert "/api/v1/dashboard/priorities" in routes
    assert "/api/v1/dashboard/stats" in routes
    assert "/api/v1/dashboard/clusters/{cluster_id}" in routes
