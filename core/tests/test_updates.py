"""The program tells about its own new versions, test versions included."""
from fastapi.testclient import TestClient

from forgehub_core import api_manage as M
from forgehub_core.app import create_app


def test_own_releases(tmp_path, monkeypatch):
    rows = [{"tag_name": "v0.2.0-beta", "html_url": "u2", "prerelease": True}, {"tag_name": "v0.3.0", "html_url": "u3", "draft": True}, {"tag_name": "v0.1.9", "html_url": "u1"}, {"tag_name": "nightly"}]

    class R:
        def __init__(self, d):
            self.d = d

        def raise_for_status(self):
            pass

        def json(self):
            return self.d
    monkeypatch.setattr(M, "__version__", "0.1.1")
    monkeypatch.setattr(M.requests, "get", lambda url, **k: R(rows if M.OWN_REPO in url else {"tag_name": "v0.6.3", "html_url": "t"}))
    with TestClient(create_app(tmp_path / "data", "tok"), headers={"X-Forgehub-Token": "tok"}) as c:
        got = c.get("/api/updates?force=true").json()
    assert got["own"] == {"latest": "v0.2.0-beta", "url": "u2", "newer": True} and got["latest"] == "v0.6.3"
    order = ["v0.1.1", "0.2.0-beta", "v0.2.0-beta.2", "0.2.0-rc1", "v0.2.0", "0.2.1-beta"]          # whoever has a test version is told when the finished one is out
    assert all(M.newer(b, a) and not M.newer(a, b) for a, b in zip(order, order[1:]))
    assert not M.newer("v0.1.0", "0.1.0") and M.numbers("nightly") == ()
