import os
import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.database import connect, invitations
from backend.seed import seed
from backend import bonus


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    path = tmp_path_factory.mktemp("bonus") / "test.db"
    db = connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{path}"))
    seed(db)
    with TestClient(create_app(db)) as c:
        yield c
    db.dispose()


def account(api, budget=1500):
    body = {"diet":"veg", "allergens":["peanut"], "city":"Bengaluru", "budget":budget}
    token = api.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization":"Bearer " + token}


def invite(api, h):
    api.post("/api/cart/items", headers=h, json={"dish_id":"D0001"})
    return api.post("/api/group", headers=h).json()["code"]


def test_group_scope(api):
    h = account(api, 700)
    assert api.get("/api/group", headers=h).json()["active"] is False
    assert api.post("/api/group", headers=h).status_code == 409
    code = invite(api, h)
    status = api.get("/api/group", headers=h).json()
    assert status["active"] is True and status["restaurant_id"] == "R001" and "code" not in status
    body = {"code":code, "allergens":["tree_nut"]}
    result = api.post("/api/group/menu", json=body).json()
    assert set(result) == {"restaurant","items"}
    assert "D0001" in {d["id"] for d in result["items"]}
    for did in ["D0002","D0003","D0010","D0026"]:
        assert api.post("/api/group/menu",json={**body,"dish_id":did}).status_code == 409
    assert api.get("/api/cart",headers={"Authorization":"Bearer "+code}).status_code == 401
    before = api.post("/api/orders/preview",headers=h).json()["confirmation_id"]
    body["dish_id"] = "D0001"
    assert api.post("/api/group/menu",json=body).is_success
    assert api.post("/api/group/menu",json=body).status_code == 409
    assert api.get("/api/cart",headers=h).json()["total"] == 686
    assert api.post("/api/orders",headers=h,json={"confirmation_id":before}).status_code == 409
    key = api.post("/api/orders/preview",headers=h).json()["confirmation_id"]
    assert api.post("/api/orders",headers=h,json={"confirmation_id":key}).is_success
    assert api.post("/api/group/menu",json=body).status_code == 410


@pytest.mark.parametrize("method",["revoke","logout","expire","rotate","clear"])
def test_close_link(api, method):
    h = account(api)
    code = invite(api,h)
    if method == "expire":
        with api.app.state.db.begin() as conn:
            conn.execute(invitations.update().values(expires=0))
    elif method == "rotate":
        api.post("/api/group",headers=h)
    elif method == "logout":
        api.post("/api/auth/logout",headers=h)
    else:
        api.delete("/api/group" if method == "revoke" else "/api/cart", headers=h)
    assert api.post("/api/group/menu",json={"code":code}).status_code == 410


def test_hinglish(api,monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY",raising=False)
    monkeypatch.setenv("CHAT_RATE_LIMIT", "500")
    h = account(api)
    def say(message):
        return api.post("/api/chat",headers=h,json={"message":message}).json()
    first = say("Bhai 300 ke andar kuch teekha veg manga do, moongfali nahi")
    assert "Haan ya nahi" in first["reply"] and first["cart"]["total"] < 300
    assert say("haan lekin ruko")["kind"] != "placed"
    assert say("cart dikhao")["kind"] == "preview"
    assert say("nahi")["kind"] == "declined"
    say("cart khali karo")
    h = account(api)
    assert say("mujhe ek masala dosa chahiye")["kind"] == "preview"
    assert say("do kar do")["cart"]["items"][0]["quantity"] == 2
    assert say("haan ji")["kind"] == "placed"
    assert say("mera order kahan hai")["order"]["status"] == "PLACED"


def test_hinglish_negations_and_phrases():
    from backend import hinglish, intent
    norm_mild, flag1 = hinglish.normalize("teekha nahi chahiye")
    assert flag1 and intent.parse(norm_mild).mild and not intent.parse(norm_mild).spicy
    norm_allergy, flag2 = hinglish.normalize("moongfali aur doodh ke bina")
    assert flag2 and set(intent.parse(norm_allergy).exclude) == {"peanut", "dairy"}
    norm_qty, flag3 = hinglish.normalize("2 dosa kar do")
    assert flag3 and intent.parse(norm_qty).quantity == 2 and "dosa" in intent.parse(norm_qty).terms
    norm_yes, flag4 = hinglish.normalize("haan ji, order kar do")
    assert flag4 and norm_yes == "yes"


def test_city_weather(api,monkeypatch):
    monkeypatch.setattr(bonus,"_weather",{})
    async def fake(self,url,**kwargs):
        assert set(kwargs["params"]) == {"latitude","longitude","current"}
        return httpx.Response(200,request=httpx.Request("GET",url),
                              json={"current":{"temperature_2m":28,"precipitation":2}})
    monkeypatch.setattr(httpx.AsyncClient,"get",fake)
    assert api.get("/api/weather/Pune").json()["rain_mm"] == 2
    async def offline(*args,**kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(httpx.AsyncClient,"get",offline)
    assert api.get("/api/weather/Pune").json()["celsius"] == 28
    assert api.get("/api/weather/Delhi").json()["unavailable"]
    assert api.get("/api/weather/unknown").status_code == 404

    # Verify MET Norway fallback when Open-Meteo fails
    monkeypatch.setattr(bonus, "_weather", {})

    async def fallback_only(self, url, **kwargs):
        if "open-meteo" in str(url):
            raise httpx.ConnectError("rate limited")
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "properties": {"timeseries": [{"data": {
                "instant": {"details": {"air_temperature": 24.5}},
                "next_1_hours": {"details": {"precipitation_amount": 0.4}}}}]}})
    monkeypatch.setattr(httpx.AsyncClient, "get", fallback_only)
    assert api.get("/api/weather/Mumbai").json() == {"celsius": 24.5, "rain_mm": 0.4, "source": "MET Norway"}
