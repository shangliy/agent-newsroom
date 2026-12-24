import json
import threading
import urllib.error
import urllib.request

import pytest

from pia import agent, sources
from pia.check import check, numbers
from pia.memory import Memory
from pia.rank import rank
from pia.models import Cost
from pia.web import make_server

TEXT = "The bridge opened in 1937. It was designed by Joseph Strauss, and it cost 35,000,000 dollars."


class Fake:
    """Scripted model: replies in order; embeds by keyword."""
    model = "fake"

    def __init__(self, *replies):
        self.replies, self.prompts, self.cost = list(replies), [], Cost()

    def reset_cost(self):
        self.cost = Cost()

    def json(self, prompt, schema, max_tokens=0):
        self.prompts.append(prompt)
        self.cost.calls += 1
        return self.replies.pop(0)

    def embed(self, texts, kind):
        return [[float("snake" in t.lower()), float("code" in t.lower()), 0.1] for t in texts]


def verdict(v, quote="It was designed by Joseph Strauss"):
    return {"verdict": v, "quote": quote}


def test_supported_claim_needs_real_quote():
    assert check("Joseph Strauss designed it.", [TEXT], Fake(verdict("supported")))["status"] == "supported"
    made_up = Fake(verdict("supported", "Strauss was the only designer of the bridge"))
    assert check("Joseph Strauss designed it.", [TEXT], made_up)["status"] == "unsupported"


def test_rules_run_before_the_model():
    m = Fake()  # any model call would fail
    assert check("It opened in 1973.", [TEXT], m)["status"] == "unsupported"
    assert check("It opened in 1937.", [], m)["status"] == "unsupported"
    assert m.prompts == []


def test_numbers_ignore_thousands_commas():
    assert numbers("35,000,000 and 1.5.") == {"35000000", "1.5"}


@pytest.mark.parametrize("v", ["contradicted", "not_stated"])
def test_model_can_reject(v):
    assert check("Ada designed it.", [TEXT], Fake(verdict(v)))["status"] == "unsupported"


def test_memory_roundtrip_and_validation(tmp_path):
    m = Memory(tmp_path / "m.json")
    m.add("snakes")
    m.add("Snakes", -0.5)
    assert Memory(m.path).preferences == [{"text": "Snakes", "weight": -0.5}]
    with pytest.raises(ValueError):
        m.add("x", 3)
    m.remove(0)
    assert Memory(m.path).preferences == []


DOCS = [sources.Document("wikipedia", "Snake", "https://e/1", "A snake."),
        sources.Document("wikipedia", "Code", "https://e/2", "Some code.")]


def test_preferences_change_order_both_ways():
    first = lambda prefs: rank("python", DOCS, prefs, Fake())[0][0].title
    assert first([{"text": "snake", "weight": 1}]) == "Snake"
    assert first([{"text": "code", "weight": 1}]) == "Code"
    assert first([{"text": "snake", "weight": -1}]) == "Code"


def test_unrelated_preference_changes_nothing_and_is_not_given_as_a_reason():
    ranked = rank("code", DOCS, [{"text": "opera", "weight": 1}], Fake())
    assert [(d.title, r) for d, _, r in ranked] == [("Code", "relevance to the question"),
                                                     ("Snake", "relevance to the question")]


def run_ask(monkeypatch, memory, *replies):
    sent = []
    doc = sources.Document("wikipedia", "Bridge", "https://e/b", TEXT, "revision 1")
    monkeypatch.setattr(sources, "search_wikipedia", lambda q: sent.append(q) or [doc])
    monkeypatch.setattr(sources, "wiki_pages", lambda titles: [doc])
    m = Fake({"queries": ["bridge"], "wants_research_papers": False}, *replies)
    return agent.ask("When did the bridge open?", m, memory), m, sent


def test_ask_flags_bad_claims_and_drops_invalid_source_numbers(monkeypatch):
    claims = [{"text": "Joseph Strauss designed it.", "sources": [1, 9]}, {"text": "It opened in 1999.", "sources": [1]},
              {"text": "It is red.", "sources": [7]}]
    r, _, _ = run_ask(monkeypatch, None, {"can_answer": True, "claims": claims}, verdict("supported"))
    assert [c["status"] for c in r["claims"]] == ["supported", "unsupported", "unsupported"]
    assert r["claims"][0]["sources"] == [1]


def test_preferences_never_reach_sources_or_answer_prompts(monkeypatch, tmp_path):
    mem = Memory(tmp_path / "m.json")
    mem.add("private-topic-xyz")
    _, m, sent = run_ask(monkeypatch, mem, {"can_answer": False, "claims": []})
    assert "private-topic-xyz" not in " ".join(m.prompts + sent)


def test_all_sources_down_is_an_error(monkeypatch):
    def down(q):
        raise OSError("down")
    monkeypatch.setattr(sources, "search_wikipedia", down)
    with pytest.raises(RuntimeError):
        agent.ask("q?", Fake({"queries": ["a"], "wants_research_papers": False}))


def test_web_memory_and_host_check(tmp_path):
    srv = make_server(Fake(), 0, tmp_path / "m.json", record=lambda r: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def post(body, **headers):
        req = urllib.request.Request(base + "/memory", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **headers})
        return json.load(urllib.request.urlopen(req))
    try:
        assert post({"preferences": [{"text": "a", "weight": 1}]})["preferences"][0]["text"] == "a"
        for body, headers, code in [({"preferences": [{"text": ""}]}, {}, 400),
                                    ({"preferences": []}, {"Host": "evil.example"}, 403),
                                    ({"preferences": []}, {"Content-Type": "text/plain"}, 415)]:
            with pytest.raises(urllib.error.HTTPError) as e:
                post(body, **headers)
            assert e.value.code == code
        assert b"Personal information agent" in urllib.request.urlopen(base + "/").read()
    finally:
        srv.shutdown()
        srv.server_close()
