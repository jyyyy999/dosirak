from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine, text

from alembic import command
from app.blocks.generic.condition import Condition, Rules
from app.engine.block import BLOCK_REGISTRY
from app.records.spec import CollectionSpec
from app.templates import list_template_keys, load_template
from tests.reminder.helpers import Device
from tests.test_migrations import _config


def test_backfill(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    cfg = _config(url)
    command.upgrade(cfg, "0006")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users(id,device_token,created_at)"
                " VALUES (1,'a',CURRENT_TIMESTAMP),(2,'b',CURRENT_TIMESTAMP)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO agents(user_id,name,enabled,created_at)"
                " VALUES (2,'old',true,CURRENT_TIMESTAMP)"
            )
        )
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM lunchboxes WHERE name='기본 도시락'")) == 2
        assert (
            conn.scalar(
                text("SELECT b.user_id FROM agents a JOIN lunchboxes b ON b.id=a.lunchbox_id")
            )
            == 2
        )


def test_manage_and_isolate(client):
    owner, other = Device(client), Device(client)
    default = owner.call("GET", "/lunchboxes").json()[0]["id"]
    box = owner.call("POST", "/lunchboxes", json={"name": "학교"}).json()["id"]
    agent = owner.create_agent({"name": "반찬"})
    move = f"/agents/{agent}/move"
    assert owner.call("GET", "/lunchboxes").json()[0]["agents"][0]["id"] == agent
    assert other.call("POST", move, json={"lunchbox_id": box}).status_code == 404
    foreign = other.call("GET", "/lunchboxes").json()[0]["id"]
    assert owner.call("POST", move, json={"lunchbox_id": foreign}).status_code == 404
    assert owner.call("POST", move, json={"lunchbox_id": box}).status_code == 204
    assert (
        owner.call("POST", "/lunchboxes/reorder", json={"ids": [box, default]}).status_code == 204
    )
    first = owner.call("GET", "/lunchboxes").json()[0]
    assert first["id"] == box and first["agents"][0]["id"] == agent
    assert (
        owner.call("PATCH", f"/lunchboxes/{default}", json={"name": "내 도시락"}).status_code == 200
    )
    assert other.call("DELETE", f"/lunchboxes/{box}").status_code == 404
    assert owner.call("DELETE", f"/lunchboxes/{default}").status_code == 409
    assert owner.call("DELETE", f"/lunchboxes/{box}").status_code == 204
    assert owner.call("GET", f"/agents/{agent}").json()["lunchbox_id"] == default


def test_catalog_and_cook(client):
    owner = Device(client)
    catalog = owner.call("GET", "/blocks").json()
    assert {m["name"] for m in catalog} == BLOCK_REGISTRY.keys()
    for m in catalog:
        assert m["display_name"] and m["description"] and m["icon"] and m["config_schema"]
        assert m["category"] in {"기록", "언제", "조건", "동작", "출력"}
        assert all(
            isinstance(m[k], list)
            for k in ("input_keys", "output_keys", "field_refs", "text_templates")
        )
    recipes = owner.call("GET", "/recipes").json()
    assert {r["key"] for r in recipes} == set(list_template_keys())
    box = owner.call("POST", "/lunchboxes", json={"name": "일상"}).json()["id"]
    for recipe in recipes:
        assert recipe["ingredients"]
        response = owner.call(
            "POST", f"/recipes/{recipe['key']}/cook", json={"lunchbox_id": box, "name": "시험"}
        )
        assert response.status_code == 201, response.text
        assert response.json()["lunchbox_id"] == box
        created = response.json()
        preview = owner.call(
            "POST", f"/agents/{created['id']}/config/validate", json={"config": created["config"]}
        ).json()
        assert preview["ok"], (recipe["key"], preview)


def test_direct_config(client):
    owner, other = Device(client), Device(client)
    raw = load_template("todo")
    agent = owner.create_agent(raw)
    path = f"/agents/{agent}/config"
    raw["steps"][-1]["config"]["when_field"] = "missing"
    preview = owner.call("POST", path + "/validate", json={"config": raw}).json()
    assert not preview["ok"]
    assert (preview["errors"][0]["step_index"], preview["errors"][0]["path"]) == (
        3,
        "steps[3].config.when_field",
    )
    raw = {"name": "변경", "steps": [{"block": "condition", "config": {"rules": []}}]}
    assert (
        owner.call("POST", path + "/validate", json={"config": raw}).json()["errors"][0]["path"]
        == "steps[0].block"
    )
    raw["steps"] = []
    body = {"base_version": 1, "config": raw}
    assert other.call("PUT", path, json=body).status_code == 404
    assert owner.call("POST", path + "/validate", json=body).json()["diff_summary"]
    assert owner.call("PUT", path, json=body).json()["version"] == 2
    assert owner.call("PUT", path, json=body).status_code == 409


async def test_condition():
    spec = CollectionSpec.model_validate(load_template("todo")["collections"][0])
    ctx = SimpleNamespace(
        now=datetime.now(UTC), get_collection=lambda key: SimpleNamespace(spec=spec)
    )
    rows = [{"collection": "tasks", "data": {"done": value}} for value in [True, False]]
    rules = [dict(field="done", op="=", value=True), dict(field="title", op="비어있음")]
    for match, expected in [("all", rows[:1]), ("any", rows)]:
        result = await Condition().run(ctx, {"records": rows}, Rules(rules=rules, match=match))
        assert result["records"] == expected


def test_reminder_where(client):
    owner = Device(client)
    config = load_template("todo")
    config["steps"][-1]["config"]["where"] = {
        "rules": [{"field": "title", "op": "=", "value": "영양제"}],
        "match": "all",
    }
    owner.create_agent(config)
    url = f"/collections/{owner.collection_id('tasks')}/records"
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for title in ["식사", "영양제"]:
        res = owner.call("POST", url, json={"data": {"title": title, "due": due, "done": False}})
        assert res.status_code == 201, res.text
        assert bool(owner.plan()) == (title == "영양제")
