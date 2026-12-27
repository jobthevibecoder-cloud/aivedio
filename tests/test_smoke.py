from app.main import engine_status

def test_engine_status_shape():
    status = engine_status()
    assert "gpu" in status
    assert "blender" in status
    assert "ffmpeg" in status
