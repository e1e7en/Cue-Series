import pytest
from fastapi.testclient import TestClient

from cinebridge.app import create_app
from cinebridge.engine import Engine
from cinebridge.series import episode_candidates


@pytest.mark.parametrize("label", ["S02E11", "第二季 第十一集", "Season 2 EP11", "S02.E11"])
def test_episode_match(label):
    sub = dict(title="星河", season=2, year=2026, start_episode=10, end_episode=12)
    items = [
        {"title": "星河", "name": f"星河.{label}.1080p", "id": "low"},
        {"title": f"星河 {label} 2160p", "id": "best", "resolution": 2160},
    ]
    assert episode_candidates(sub, items) == {11: "best"}


@pytest.mark.parametrize("quality,subs,expected", [
    ("auto", "auto", {1: "uhd", 2: "hd", 3: "unknown"}),
    ("2160", "auto", {1: "uhd"}),
    ("1080", "auto", {1: "cn"}),
    ("720", "auto", {2: "hd"}),
    ("2160_1080", "auto", {1: "uhd"}),
    ("1080_720", "auto", {1: "cn", 2: "hd"}),
    ("2160_1080", "zh", {1: "cn"}),
    ("2160", "zh", {}),
])
def test_quality_policy(quality, subs, expected):
    sub = dict(title="星河", season=1, year=None, start_episode=1, end_episode=None,
               quality=quality, subtitles=subs)
    items = [
        dict(title="星河", name="星河.S01E01.4K", id="uhd"),
        dict(title="星河", name="星河.S01E01.1080p.简繁中字", id="cn"),
        dict(title="星河", name="星河.S01E02", resolution=720, id="hd"),
        dict(title="星河", name="星河.S01E03", id="unknown"),
    ]
    assert episode_candidates(sub, items) == expected


@pytest.mark.parametrize(
    "name",
    [
        "星河 S01E10",
        "星河 S01E12",
        "星河 S02E11",
        "星河 S00E11",
        "星河外传 S01E11",
        "星河 S01E11-E13",
        "星河 S01E11-12",
        "星河 S01E11E12",
        "星河 更新至第11集",
        "星河 第11集 合集",
        "星河 第11集-第12集",
        "星河 S01E11 预告",
        "星河 S01E11 花絮",
        "星河 S01E11 2010",
        "星河 S01E11 Complete",
        "星河 S01E11-12集",
        "星河 全11集",
    ],
)
def test_ignore_ambiguous_or_out_of_scope(name):
    sub = dict(title="星河", season=1, year=2026, start_episode=11, end_episode=11)
    assert not episode_candidates(sub, [{"name": name, "title": name, "id": "bad"}])


@pytest.fixture
def cue(tmp_path):
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    store = app.state.store
    store.save_connection(
        dict(id="native", kind="p115", name="115", config={"cookie": "private", "root": "/我的影视"})
    )
    return client, store, app.state.engine


def add(client, **kwargs):
    body = {"title": "星河", "start_episode": 11, **kwargs}
    response = client.post("/api/series", json=body)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def seed(store, name, n):
    store.cache_resource(dict(title=name, name=name, magnet=f"magnet:?xt=urn:btih:{n:040x}"), "import")


def test_douban_follow(cue, monkeypatch):
    from cinebridge.connectors import DoubanSource

    client, store, engine = cue
    monkeypatch.setattr(engine, "sync", lambda sid: None)
    body = {"input": "example", "enabled": True}
    sub = client.post("/api/cue/douban", json=body).json()["subscription"]
    assert not sub.get("auto_series")
    sid = sub["id"]
    client.post("/api/cue/douban", json={**body, "auto_series": True, "quality": "1080", "subtitles": "zh"})

    def wish(num, title):
        return dict(subject_id=str(num), title=title, douban_status="wish")

    engine.ingest(sid, [wish(1, "历史剧")])
    items = [wish(2, "星河 第二季"), wish(3, "长夜"), wish(4, "新剧")]
    engine.ingest(sid, items)
    pages = {
        "2": '<div id="info">集数: 12</div>',
        "3": '<script type="application/ld+json">{"@type":"Movie"}</script>',
        "4": "验证码",
    }
    monkeypatch.setattr(DoubanSource, "_fetch_html", lambda self, url: pages[url.split("/")[-2]])
    seed(store, "星河 S02E01 1080p 中字", 1)
    seed(store, "长夜", 2)
    for _ in range(4):
        engine.search_waiting()
    engine.scan_series()
    assert {t["title"] for t in store.tasks()} == {"星河 S02E01", "长夜"}
    series, = store.series()
    assert (series["season"], series["end_episode"]) == (2, 12)
    assert (series["quality"], series["subtitles"]) == ("1080", "zh")
    store.change_series(series["id"], "pause")
    engine.ingest(sid, items)
    engine.search_waiting()
    assert not store.series()[0]["enabled"]
    assert {w["subject_id"]: w["status"] for w in store.watchlist()} == {
        "1": "baseline", "2": "series", "3": "queued", "4": "classifying",
    }
    client.post("/api/cue/douban", json={**body, "auto_series": False})
    engine.ingest(sid, [wish(5, "普通想看")])
    states = {w["subject_id"]: w["status"] for w in store.watchlist()}
    assert states["4"] == "needs_review" and states["5"] == "waiting"
    assert not store.series()[0]["enabled"]
    store.set_setting("mode", "magnet")
    assert client.post("/api/cue/douban", json={**body, "auto_series": True}).status_code == 400


def test_follow_new_release_late_gap_and_restart(cue):
    client, store, engine = cue
    sid = add(client)
    seed(store, "星河 第10集", 10)
    seed(store, "星河 EP12 1080p", 12)
    engine.scan_series()
    assert len(store.tasks()) == 1
    task = store.tasks()[0]
    assert task["downloader_id"] == "native"
    assert task["folder"].startswith("/我的影视/星河/Season 01/星河 S01E12")
    store.update_task(task["id"], status="completed")
    store.delete_task(task["id"])
    seed(store, "星河 第12集 4K", 112)
    seed(store, "星河 S01E11", 11)
    engine = Engine(store)
    engine.scan_series()
    assert not store.tasks()  # scheduled cooldown
    assert client.post(f"/api/series/{sid}/check").is_success
    engine.scan_series()
    assert [t["title"] for t in store.tasks()] == ["星河 S01E11"]
    assert client.get("/api/cue/state").json()["series"][0]["episodes"] == [
        {"episode": 11, "status": "queued", "task_id": store.tasks()[0]["id"]},
        {"episode": 12, "status": "completed", "task_id": None},
    ]


def test_pause_mode_delete_and_race(cue, monkeypatch):
    client, store, engine = cue
    sid = add(client)
    seed(store, "星河 第11集", 11)
    assert client.post("/api/series", json={"title": " 星河 "}).status_code == 400
    assert client.post("/api/series", json={"title": "星河", "season": 0}).status_code == 422
    assert (
        client.post("/api/series", json={"title": "另一部", "start_episode": 5, "end_episode": 4}).status_code
        == 400
    )
    client.post(f"/api/series/{sid}/pause")
    engine.scan_series()
    assert not store.tasks()
    client.post(f"/api/series/{sid}/resume")
    store.set_setting("mode", "magnet")
    engine.scan_series()
    assert not store.tasks()
    store.set_setting("mode", "115")
    resolve = engine.resolve

    def stop_during_resolve(rid):
        client.delete(f"/api/series/{sid}")
        return resolve(rid)

    monkeypatch.setattr(engine, "resolve", stop_during_resolve)
    engine.scan_series()
    assert not store.tasks()
    assert not client.get("/api/cue/state").json()["series"]


def test_scan_and_verify_115(cue):
    client, store, engine = cue
    sid = add(client, end_episode=12)
    seed(store, "星河 第11集", 11)
    seed(store, "星河 第12集", 12)
    seed(store, "星河 第13集", 13)
    submissions = []

    class Remote:
        def prepare(self, folder):
            pass

        def submit(self, magnet, folder):
            submissions.append(folder)

        def status(self, info_hash, folder):
            return {"status": "finished"}

        def media_files(self, folder):
            return [{"name": "episode.mkv", "size": 100}]

    engine.downloader_factory = lambda c: Remote()
    engine.scan_series()
    engine.tick()
    client.post(f"/api/series/{sid}/check")
    engine.scan_series()
    engine.tick()
    assert len(submissions) == 2
    assert all(t["status"] == "completed" for t in store.tasks())
    assert client.get("/api/cue/state").json()["series"][0]["finished"]
    assert client.delete(f"/api/series/{sid}").is_success
    assert len(store.tasks()) == 2


def test_unbind_and_demo(cue, tmp_path):
    client, store, engine = cue
    add(client)
    store.unbind_p115()
    assert not client.get("/api/cue/state").json()["series"][0]["enabled"]
    assert client.post("/api/series", json={"title": "另一部"}).status_code == 400
    demo = TestClient(create_app(tmp_path / "demo", worker=False, demo_mode=True))
    assert demo.post("/api/series", json={"title": "星河"}).status_code == 403


def test_failed_resolves_do_not_block_future_episodes(cue, monkeypatch):
    client, store, engine = cue
    sid = add(client, start_episode=1)
    for ep in range(1, 17):
        seed(store, f"星河 S01E{ep:02d}", ep)
    resolve = engine.resolve

    def unreliable(rid):
        magnet = resolve(rid)
        if int(magnet[-40:], 16) <= 10:
            raise RuntimeError("private upstream message")
        return magnet

    monkeypatch.setattr(engine, "resolve", unreliable)
    engine.scan_series()
    assert not store.tasks()
    assert "private" not in store.series()[0]["message"]
    client.post(f"/api/series/{sid}/check")
    engine.scan_series()
    assert len(store.tasks()) == 5
    assert {e["episode"] for e in store.series()[0]["episodes"]} == set(range(11, 16))


def test_failed_cancelled_and_unknown_are_not_resubmitted(cue):
    client, store, engine = cue
    sid = add(client)
    for ep in range(11, 14):
        seed(store, f"星河 EP{ep}", ep)
    engine.scan_series()
    for task, status in zip(store.tasks(), ("failed", "needs_review", "cancelled"), strict=True):
        store.update_task(task["id"], status=status)
    client.post(f"/api/series/{sid}/check")
    engine.scan_series()
    assert sorted(t["status"] for t in store.tasks()) == ["cancelled", "failed", "needs_review"]


def test_unlabelled_season_only_matches_first():
    item = dict(name="Night.Signal.EP07.1080p", title="Night Signal", id="episode")
    sub = dict(title="Night Signal", season=2, year=None, start_episode=1, end_episode=None)
    assert episode_candidates(sub, [item]) == {}
    assert episode_candidates(dict(sub, season=1), [item]) == {7: "episode"}


def test_same_magnet_is_not_two_episodes(cue):
    client, store, engine = cue
    add(client)
    seed(store, "星河 S01E11", 11)
    seed(store, "星河 S01E12", 11)
    engine.scan_series()
    assert len(store.tasks()) == len(store.series()[0]["episodes"]) == 1


def test_quality_update_preserves_progress(cue):
    client, store, engine = cue
    sid = add(client, quality="2160")
    seed(store, "星河 S01E11 2160p", 11)
    seed(store, "星河 S01E12 1080p", 12)
    engine.scan_series()
    assert len(store.tasks()) == 1
    url = f"/api/series/{sid}/quality"
    assert client.post(url, json={"quality": "wrong"}).status_code == 422
    assert client.post(url, json={"quality": "1080", "subtitles": "auto"}).is_success
    engine.scan_series()
    assert len(store.tasks()) == 2
    assert [e["episode"] for e in store.series()[0]["episodes"]] == [11, 12]


def test_migrate_existing_series(cue):
    from cinebridge.core import Store

    client, store, engine = cue
    sid = add(client)
    seed(store, "星河 S01E11", 11)
    engine.scan_series()
    store.change_series(sid, "pause")
    with store.write_db() as db:
        db.execute("ALTER TABLE series DROP COLUMN quality")
        db.execute("ALTER TABLE series DROP COLUMN subtitles")
    migrated, = Store(store.directory).series()
    assert migrated["quality"] == migrated["subtitles"] == "auto"
    assert not migrated["enabled"] and migrated["episodes"][0]["episode"] == 11


def test_recent_cache_and_partial_outage(cue, monkeypatch):
    import importlib

    client, _, _ = cue
    calls = []

    def recent(kind):
        calls.append(kind)
        if kind == "movie":
            raise TimeoutError
        return [{"id": "123", "title": "星河", "kind": kind, "cover": "internal"}]

    monkeypatch.setattr(importlib.import_module("cinebridge.app"), "recent_titles", recent)
    for _ in range(2):
        assert client.get("/api/recent").json()["items"] == [{"id": "123", "title": "星河", "kind": "tv"}]
    assert calls == ["movie", "tv"]
    monkeypatch.setenv("CUE_NO_RECENT", "1")
    assert client.get("/api/recent").json()["items"] == []


def test_rss_follow(cue, monkeypatch):
    from cinebridge import connectors

    client, store, engine = cue
    add(client)
    config = {"url": "https://example.org/feed", "token": "private"}
    response = client.post("/api/connections", json={"name": "feed", "kind": "rss", "config": config})
    assert response.is_success and "private" not in response.text
    xml = f"""<rss><channel><item><title>星河.S01E11.1080p</title>
    <enclosure url="magnet:?xt=urn:btih:{11:040x}"/></item>
    <item><title>星河.S01E12</title><link>https://example.org/file</link></item></channel></rss>"""
    monkeypatch.setattr(connectors, "limited_get", lambda *a, **kw: xml.encode())
    engine.scan_series()
    assert [t["title"] for t in store.tasks()] == ["星河 S01E11"]
    xml = "<!DOCTYPE rss><rss><channel/></rss>"
    assert engine.search("星河", fresh=True)["errors"]


def test_gateway_next_episode(cue, monkeypatch):
    from cinebridge.connectors import GatewaySource

    client, store, engine = cue
    add(client)
    engine.default_gateway = "https://example.org"
    calls = []

    def search(self, query):
        calls.append(query)
        if query != "星河 S01E11":
            return []
        return [{"title": "星河", "name": query, "ref": "episode", "magnet": f"magnet:?xt=urn:btih:{11:040x}"}]

    monkeypatch.setattr(GatewaySource, "search", search)
    engine.scan_series()
    assert calls == ["星河", "星河 S01E11"]
    assert [t["title"] for t in store.tasks()] == ["星河 S01E11"]


def test_juying_incremental(cue, monkeypatch):
    import httpx

    from cinebridge.juying import JuyingSource
    from cinebridge.p115 import P115Direct

    client, store, engine = cue
    assert not any(c["kind"] == "juying" for c in store.connections())
    res = client.post("/api/connections", json={
        "kind": "juying", "name": "聚影", "config": {"url": "https://other.invalid", "token": "local-key"}
    })
    assert res.is_success and "local-key" not in res.text
    assert res.json()["config"]["url"] == "https://www.jying.top"
    sid = add(client, quality="1080", subtitles="zh")
    rows = [{"fid": "11", "n": "星河.S01E11.1080p.中字.mkv"},
            {"fid": "12", "n": "星河.S01E12.720p.中字.mp4"},
            {"fid": "13", "n": "星河.S01E13.1080p.mkv"},
            {"fid": "14", "n": "星河.S01E14.1080p.中字.txt"}]
    received = []

    def handle(request):
        url = request.url
        if url.host == "www.jying.top":
            assert request.headers["X-API-Key"] == "local-key" and "cookie" not in request.headers
            if url.path == "/api/read/v1/movies/":
                assert url.params["q"] == "星河"
                return httpx.Response(200, json={"results": [{"title": "星河", "id": 3, "release_year": 2026}]})
            assert url.path == "/api/read/v1/movie/3/resources/"
            return httpx.Response(200, json={"resources": [
                {"share_link": "https://115.com.evil.invalid/s/abcdef?password=K8cQ"},
                {"share_link": "https://115.com/s/abcdef", "extraction_code": "K8cQ"}
            ]})
        assert url.host == "webapi.115.com" and "X-API-Key" not in request.headers
        if url.path == "/share/snap":
            assert url.params["receive_code"] == "K8cQ"
            batch = rows if url.params["cid"] == "9" else [{"cid": "9", "n": "星河 全24集"}]
            return httpx.Response(200, json={"state": True, "data": {"list": batch}})
        assert url.path == "/share/receive"
        received.append(request.content)
        return httpx.Response(200, json={"state": True})

    transport = httpx.MockTransport(handle)
    orig = JuyingSource.__init__

    def setup(self, config, factory):
        orig(self, config, factory)
        headers = self.http.headers
        self.http.close()
        self.http = httpx.Client(headers=headers, transport=transport)

    monkeypatch.setattr(JuyingSource, "__init__", setup)
    monkeypatch.setattr(P115Direct, "prepare", lambda self, folder: "777")
    monkeypatch.setattr(P115Direct, "media_files", lambda self, folder: ["episode.mkv"])
    with httpx.Client(transport=transport) as http:
        engine.downloader_factory = lambda c: P115Direct(c["config"], http=http)
        result = client.get("/api/search", params={"q": "星河"})
        assert len(result.json()["items"]) == 3, result.text
        assert not any(x in result.text for x in ("K8cQ", "_share", "local-key", "/s/abcdef"))
        engine.scan_series()
        assert len(store.tasks()) == 1
        engine.tick()
        assert store.tasks()[0]["status"] == "completed"
        assert len(received) == 1 and b"file_id=11" in received[0] and b"cid=777" in received[0]
        rows.append({"fid": "22", "n": "星河.S01E12.1080p.中字.mkv"})
        client.post(f"/api/series/{sid}/check")
        engine.scan_series()
        engine.tick()
        assert len(received) == 2 and b"file_id=22" in received[1]
        assert all(t["magnet"] == "" for t in store.tasks())
        assert "K8cQ" not in client.get("/api/cue/state").text
        rid = result.json()["items"][0]["id"]
        assert client.post("/api/tasks", json={"resource_id": rid}).is_success
        engine.tick()
        assert len(received) == 2


def test_juying_failure_keeps_gateway(cue, monkeypatch):
    from cinebridge.connectors import GatewaySource
    from cinebridge.juying import JuyingSource

    _, store, engine = cue
    store.save_connection({"kind": "juying", "name": "聚影", "config": {"token": "demo-key"}})
    engine.default_gateway = "https://example.org"
    monkeypatch.setattr(JuyingSource, "read", lambda *a, **kw: [{"id": "1", "title": "星河"}])
    monkeypatch.setattr(GatewaySource, "search", lambda *a: [{"title": "星河", "ref": "123"}])
    def unavailable(c):
        raise ValueError("115 未登录")

    engine.downloader_factory = unavailable
    result = engine.search("星河")
    assert result["items"][0]["ref"] == "123"
    assert result["errors"][0]["source"] == "聚影"
