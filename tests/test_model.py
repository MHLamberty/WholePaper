"""The model is used only if it is exactly the expected file."""
import hashlib
import http.server
import threading

import pytest

from wholepaper import model


@pytest.fixture
def shop(tmp_path):
    """A local server in place of Hugging Face. Tests must never use the internet."""
    shelf = tmp_path / "shelf"
    shelf.mkdir()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a): super().__init__(*a, directory=str(shelf))
        def log_message(self, *a): pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield shelf, f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


def entry(data):
    return len(data), hashlib.sha256(data).hexdigest()


def test_downloads_checks_and_does_not_repeat(shop, tmp_path):
    shelf, source = shop
    data = b"m" * 700_000
    (shelf / "model.onnx").write_bytes(data)
    seen = []
    folder = model.fetch(tmp_path / "to", lambda done, total: seen.append((done, total)), source, {"model.onnx": entry(data)})
    assert (folder / "model.onnx").read_bytes() == data and seen[-1] == (700_000, 700_000)
    (shelf / "model.onnx").unlink()                                 # a second call needs no download
    model.fetch(tmp_path / "to", source=source, files={"model.onnx": entry(data)})


@pytest.mark.parametrize("served", [b"evil", b"x" * 9, b"longer than it should be"])
def test_wrong_files_are_refused(shop, tmp_path, served):
    shelf, source = shop
    (shelf / "model.onnx").write_bytes(served)
    with pytest.raises(model.ModelError, match="not the expected file"):
        model.fetch(tmp_path / "to", source=source, files={"model.onnx": entry(b"good file")})
    assert list((tmp_path / "to").iterdir()) == []


def test_no_connection_is_a_plain_error(tmp_path):
    with pytest.raises(model.ModelError, match="could not download"):
        model.fetch(tmp_path, source="http://127.0.0.1:9/", files={"model.onnx": entry(b"x")})
    assert list(tmp_path.iterdir()) == []


def test_a_named_folder_is_never_silently_replaced(tmp_path, monkeypatch):
    assert model.find_model(tmp_path) is None
    (tmp_path / "model.onnx").write_bytes(b"")
    assert model.find_model(tmp_path) == tmp_path
    monkeypatch.setenv("WHOLEPAPER_MODEL", str(tmp_path / "gone"))
    assert model.find_model() is None
