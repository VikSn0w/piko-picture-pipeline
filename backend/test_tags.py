import json
import time
from uuid import uuid4

from backend import config
from backend.conftest import enable_auth
from backend.database import connect
from backend.services.tags import derive_tags


def tags(prompt, **settings):
    base = {"model": "lustify10", "prompt": prompt, "width": 1024, "height": 1536, **settings}
    return derive_tags(None, None, base)


def test_settings_tags():
    t = derive_tags(None, None, {"model": "zimage", "prompt": "x", "width": 1536, "height": 1024,
                                  "hires": {"scale": 1.5, "denoise": 0.5}, "loras": [{"name": "a", "weight": 1}]})
    assert {"model:zimage", "type:text", "format:landscape", "feature:hires", "feature:lora"} <= set(t)
    assert "format:portrait" in derive_tags(None, None, {"model": "wai", "prompt": "", "width": 832, "height": 1216})
    assert "format:square" in derive_tags(None, None, {"model": "wai", "prompt": "", "width": 1024, "height": 1024})


def test_job_type_tags():
    s = {"model": "wai", "prompt": ""}
    assert "type:upscale" in derive_tags("upscale", None, s)
    parent = str(uuid4())
    assert "type:revision" in derive_tags("inpaint", parent, s) and "type:revision" in derive_tags("img2img", parent, s)
    assert "type:base-image" in derive_tags("img2img", None, s)  # "Use as base": no parent job
    assert "type:text" in derive_tags("generation", None, s)


def test_subject_and_style_keywords():
    t = tags("Amateur candid photo, iPhone mirror selfie of a woman in a bedroom at night")
    assert {"subject:person", "subject:selfie", "subject:night", "style:photo"} <= set(t)
    t = tags("Oil painting on canvas of four jazz musicians in a room")
    assert {"subject:person", "style:painting"} <= set(t) and "style:photo" not in t
    assert "subject:animal" in tags("a cat on a roof") and "subject:scenery" in tags("a lake at sunrise")


def test_nsfw_is_a_whole_word_match_on_the_positive_prompt():
    assert "content:nsfw" in tags("completely naked woman, from behind")
    assert "content:nsfw" in tags("masterpiece, explicit nsfw")
    assert "content:nsfw" in tags("rating_explicit, 1girl")
    assert "content:nsfw" not in tags("a sexy dress, cockpit view, classic car")      # whole words only
    assert "content:nsfw" not in tags("a woman in a coat, no nudity, without nsfw")  # negated words are ignored
    assert "content:nsfw" not in tags("a woman in a red coat on a street")


def test_unknown_model_never_breaks_tagging():
    assert not any(t.startswith("model:") for t in derive_tags(None, None, {"model": "../x y", "prompt": "a"}))
    assert derive_tags(None, None, {}) == ["type:text"]


def _job(user_id, prompt, model="wai", note=None, images=1):
    job_id = str(uuid4())
    files = [f"/images/{job_id}_{i}.png" for i in range(images)]
    with connect() as db:
        db.execute("INSERT INTO generations (id, created, settings, state, images, user_id) VALUES (?,?,?,?,?,?)",
                   (job_id, time.time(), json.dumps({"model": model, "prompt": prompt, "width": 1024, "height": 1536}),
                    "completed", json.dumps(files), user_id))
        if note:
            db.execute("INSERT INTO image_gallery (job_id, image, note, updated) VALUES (?,?,?,?)",
                       (job_id, files[0], note, time.time()))
    return job_id


def _admin(client):
    enable_auth(client)
    with connect() as db:
        return db.execute("SELECT id FROM users WHERE username=?", ("admin",)).fetchone()["id"]


def test_history_filters_by_tags_exclusion_and_search(client):
    me = _admin(client)
    tag_nsfw = _job(me, "naked woman from behind", model="lustify10")
    tag_city = _job(me, "a street at night in the rain", model="zimage", note="favourite lighting")
    tag_cat = _job(me, "a cat on a roof", model="wai")

    def ids(**params):
        r = client.get("/api/generations/history", params=params)
        assert r.status_code == 200, r.text
        return {j["id"] for j in r.json()["items"]}, r.json()["total"]

    all_ids, total = ids()
    assert {tag_nsfw, tag_city, tag_cat} <= all_ids
    assert ids(tags="model:zimage")[0] == {tag_city}
    assert tag_nsfw not in ids(exclude="content:nsfw")[0] and tag_cat in ids(exclude="content:nsfw")[0]
    assert ids(tags="subject:night,model:zimage")[0] == {tag_city}
    assert ids(tags="subject:night,model:wai")[0] == set()
    assert ids(q="street rain")[0] == {tag_city}                 # every word, any order
    assert ids(q="FAVOURITE")[0] == {tag_city}                   # notes are searched, case-insensitively
    assert ids(q="lustify")[0] == {tag_nsfw}                     # and tags (model:lustify10)
    assert ids(q="100%")[0] == set() and ids(q="_")[0] == set()  # LIKE wildcards are literal
    assert ids(tags="model:zimage", q="cat")[0] == set()
    _, filtered_total = ids(tags="model:wai")
    assert filtered_total == 1                                    # the total follows the filter
    assert client.get("/api/generations/history", params={"tags": "Bad Tag!"}).status_code == 422
    assert client.get("/api/generations/history", params={"exclude": ",".join(["a"] * 13)}).status_code == 422


def test_history_items_carry_their_tags_and_collections_count_images(client):
    me = _admin(client)
    jid = _job(me, "a woman on a beach, photo", model="juggernaut", images=3)
    item = next(j for j in client.get("/api/generations/history").json()["items"] if j["id"] == jid)
    assert {"model:juggernaut", "subject:person", "subject:scenery", "style:photo"} <= set(item["tags"])
    rows = {c["tag"]: c for c in client.get("/api/gallery/collections").json()["collections"]}
    assert rows["model:juggernaut"]["images"] == 3 and rows["model:juggernaut"]["jobs"] == 1


def test_collections_are_private_and_need_a_login(client):
    me = _admin(client)
    _job(me, "my private cat", model="wai")
    client.cookies.clear()
    assert client.get("/api/gallery/collections").status_code in (401, 403)
    assert client.get("/api/generations/history").status_code in (401, 403)


def test_tag_index_is_rebuilt_after_it_is_dropped(client):
    me = _admin(client)
    jid = _job(me, "a cat", model="wai")
    assert client.get("/api/generations/history", params={"tags": "subject:animal"}).json()["total"] >= 1
    with connect() as db:
        db.execute("DELETE FROM job_tags")
        db.execute("DELETE FROM job_tag_index")
    r = client.get("/api/generations/history", params={"tags": "subject:animal"}).json()
    assert jid in {j["id"] for j in r["items"]}


def test_history_filters_on_visibility_rating_and_sort(client):
    me = _admin(client)
    plain = _job(me, "plain one")
    loved = _job(me, "loved one")
    mixed = _job(me, "two images", images=2)
    with connect() as db:
        db.execute("INSERT INTO image_gallery (job_id, image, rating, updated) VALUES (?,?,?,?)",
                   (loved, f"/images/{loved}_0.png", 5, time.time()))
        db.execute("INSERT INTO image_gallery (job_id, image, hidden, updated) VALUES (?,?,?,?)",
                   (plain, f"/images/{plain}_0.png", 1, time.time()))
        db.execute("INSERT INTO image_gallery (job_id, image, hidden, updated) VALUES (?,?,?,?)",
                   (mixed, f"/images/{mixed}_0.png", 1, time.time()))   # its second image stays visible
        db.execute("UPDATE generations SET started_at=1, finished_at=9 WHERE id=?", (plain,))
        db.execute("UPDATE generations SET started_at=1, finished_at=3 WHERE id=?", (loved,))

    def ids(**params):
        r = client.get("/api/generations/history", params=params)
        assert r.status_code == 200
        return [j["id"] for j in r.json()["items"]]

    assert {plain, loved, mixed} <= set(ids())                       # default: unchanged for existing clients
    assert plain not in ids(visibility="visible") and {loved, mixed} <= set(ids(visibility="visible"))
    assert set(ids(visibility="hidden")) >= {plain, mixed} and loved not in ids(visibility="hidden")
    assert ids(rating=5) == [loved] and loved not in ids(rating=0)
    order = ids(sort="rating")
    assert order.index(loved) < order.index(plain)
    fast = ids(sort="duration")
    assert fast.index(loved) < fast.index(plain) < fast.index(mixed)  # no timing goes last
    assert ids(sort="oldest")[0] != ids(sort="newest")[0]
    assert client.get("/api/generations/history", params={"sort": "random"}).status_code == 422
    assert client.get("/api/generations/history", params={"rating": 9}).status_code == 422
