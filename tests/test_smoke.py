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
