from blender.environment_builder import classify_location
from app.main import app, engine_status, project_path


def test_engine_status_shape():
    status = engine_status()
    assert "gpu" in status
    assert "blender" in status
    assert "ffmpeg" in status


def test_fastapi_application_has_mcp_mount():
    paths = {getattr(route, "path", "") for route in app.routes}
    assert any(path.startswith("/mcp") for path in paths)


def test_project_id_rejects_path_traversal():
    import pytest
    with pytest.raises(ValueError):
        project_path("../../outside")


def test_environment_classifier_selects_reusable_archetypes():
    assert classify_location({"name": "Achieng's family home", "description": "living room with a sofa"}) == "home"
    assert classify_location({"name": "Iron House", "environment_type": "gym"}) == "gym"
    assert classify_location({"name": "Kariobangi Market", "description": "open stalls and grocery shelves"}) == "shop"
    assert classify_location({"name": "Mwangaza Primary School", "description": "classroom and blackboard"}) == "school"
    assert classify_location({"name": "County Referral Hospital", "description": "patient ward"}) == "medical"
    assert classify_location({"name": "Main Street", "description": "exterior road and bus stop"}) == "street"
    assert classify_location({"name": "Sagana Depot", "environment_type": "warehouse"}) == "warehouse"
    assert classify_location({"name": "Boardroom", "description": "meeting table and executive chairs"}) == "office"
    assert classify_location({"name": "Unmapped place", "description": "a mysterious hall"}) == "interior"
