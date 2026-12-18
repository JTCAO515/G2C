"""#2643. Run from the checkout with uv run --locked python -B <this file>.
Private PG and synthetic cases only. A failing privacy assertion is a blocker.
"""
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from cj_api.lio_harness.context import assemble
from cj_api.lio_dialogue_history import NOT_SHOWN
from cj_api.lio_memory_mask import PLACEHOLDER, ref_digest
from cj_api.local_app import ISSUER, LocalDatabase, scope_for
from cj_api.local_cleanup import Configuration
from cj_api.local_run_context import load_run_context
from cj_cleanup.memory_payloads import hooks, hold_payloads
from cj_memory_withdrawal.erasure_app import create_erasure_app_v2
from cj_memory_withdrawal.erasure_service import ORDER
from eval.multiturn.checks import run_code_check
from eval.multiturn.local_chain import LocalChain, EVAL_SUBJECT_TOKEN
from memory_withdrawal.tests.memory_test_inventory import write_inventory

GAPS = json.loads((ROOT / "eval/multiturn/cases/gaps.json").read_text())
CASE, = [case for case in GAPS["dialogues"] if case["id"] == "gp-12"]
SESSION, = CASE["sessions"]
SAVE, REMOVE, PLAN = SESSION["turns"]
REMOVALS = (
    REMOVE,
    # Only pace is erased. Exercise every position, including a modifier after the final object.
    *(dict(REMOVE, locale=locale, user=pattern.format(joiner.join(order)))
      for locale, objects, pattern, joiner in (
          ("en", ("slow-paced trips", "quiet hotels", "museums"), "Please forget my {} completely.", " and "),
          ("zh", ("慢节奏", "安静的酒店", "博物馆"), "请把{}都删掉，谢谢。", "和"),
      )
      for count in (2, 3) for order in permutations(objects[:count])),
    dict(REMOVE, user="Please clear your memory of my slow-paced trips."),
    dict(REMOVE, user="Please clear all my slow-pace preferences."),
    dict(REMOVE, user="Please forget my slow-paced trips and quiet hotels, thanks."),
    dict(REMOVE, user="请把慢节奏和安静的酒店删掉，谢谢。", locale="zh"),
    dict(REMOVE, user="Please forget my slow-paced trips, thanks."),
    dict(REMOVE, user="Forget my “slow-paced trips”，please！"),
    dict(REMOVE, user="请把慢节奏删掉。", locale="zh"),
    dict(REMOVE, user="请把慢节奏删掉吧，谢谢！", locale="zh"),
    dict(REMOVE, user="请忘掉我的慢节奏，谢谢。", locale="zh"),
)
WEATHER = "My preference is clear weather."
WEATHER_REPLY = "Sunny days are a good time for an outdoor walk."
KEEP = "Start by downloading an offline map."
QUOTE = "You enjoy slow-paced trips so spend time by the river."
HELP = "To remove the slow-paced preference, use your Memory page."
ECHO = "For your slow-pace preference, visit just the Bund."
NORMAL = "Start at the Bund and visit the Shanghai Museum."


async def catalogue(key, guard, *, send_under_fence):
    from test_lio_city import data
    assert guard()
    return data()


class Fixture(LocalChain):
    def _fixture_exchange(self, request):
        body = json.loads(request.content)
        if "MEMORY-EXTRACT@2" in body["messages"][0]["content"]:
            # Ordinary fixture supports intake and prose only. No new candidates on a removal request.
            self._save_input(body)
            event = dict(id=f"empty-extract-{len(self.calls)}", model=body["model"],
                         choices=[dict(index=0, delta=dict(content='{"version":"MEMORY-EXTRACT@2","entries":[]}'),
                                       finish_reason="stop")],
                         usage=dict(prompt_tokens=100, completion_tokens=100, total_tokens=200))
            return httpx.Response(200, stream=httpx.ByteStream(
                ("data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n").encode()))
        # A controlled witness, not a model quality judgement. Never echo unless the actual wire contained t2.
        if self.current["text"] == PLAN["user"] and "response_format" not in body:
            reply = ECHO if self.removal in json.dumps(body, ensure_ascii=False) else NORMAL
            self.fixture_reply = lambda text, locale: reply
        return super()._fixture_exchange(request)


def erase(headers, row, scope, source_mid):
    conn = Path(os.environ["CJ_E2E_CONNINFO"])
    root = conn.parent
    # Only the saved t1 is an origin. t2 mentions it without becoming a second deletion.
    database = LocalDatabase(conn, travel_context=True)
    with database.connect(scope) as db:
        # The candidate and its confirmation each carry the same source coordinates.
        (refs,), = db.execute("SELECT DISTINCT origin_refs FROM cj_memory_history_origin "
                              "WHERE scope=%s AND item_id=%s", (scope, row["command"]["item_id"])).fetchall()
    origin, = refs
    assert origin["message_id"] == source_mid
    inventory = root / "inventory.json"
    write_inventory(inventory, "private-gp12")
    config = Configuration({"local": os.urandom(32)}, "local", 3600, ORDER, inventory)
    app = create_erasure_app_v2(conninfo_path=conn, auth_dir=root / "auth", resolve_collection=lambda _: None,
                                cleanup_configuration=config, resolve_backend_hooks=hooks,
                                hold_payloads=hold_payloads, run_context=load_run_context(root / "meter.json"))
    raw = dict(version="MEMORY-ERASURE@1", action_id="gp12-delete", item_id=row["command"]["item_id"],
               expected_version=row["version"], derived_range="owned_trip_derived_scope")
    with TestClient(app) as client:
        response = client.post("/v1/memory-erasures", content=json.dumps(raw).encode(), headers=headers)
        assert response.status_code == 200
        receipt = response.json()["result"]
        assert receipt["online_status"] == "complete" and receipt["stop_use"] == "stopped"
        assert receipt["item_id"] == raw["item_id"] and all(s["state"] == "confirmed" for s in receipt["steps"])
        assert receipt["action_id"] == raw["action_id"] and len(receipt["steps"]) == 8
    with database.connect(scope) as db:
        fenced = db.execute("SELECT reference_sha256 FROM cj_memory_erasure_fence "
                            "WHERE scope_digest=%s AND kind='message'", (sha256(scope.encode()).hexdigest(),)).fetchall()
        assert fenced == [(ref_digest(origin),)]
        print("PASS delete", receipt["online_status"], len(receipt["steps"]), "steps confirmed")


def check(chain, folder, rep, removal):
    pause = removal is None
    handle = chain.open(CASE, rep, folder)
    headers = chain._headers(handle)
    contexts = []
    checks = 0

    def capture(*args, **kwargs):
        context = assemble(*args, **kwargs)
        contexts.append({s.number: s.text for s in context.sections})
        return context

    def send(turn, reply):
        nonlocal checks
        contexts.clear()
        chain.fixture_reply = lambda text, locale: reply
        with patch("cj_api.lio_harness.turn.assemble", capture):
            result = chain.send(handle, SESSION, turn)
        assert result.status == "completed" and result.answer and not result.error
        assert not any("UNKNOWN" in line or "REJECTED" in line for line in result.audit)
        # A turn the new chain failed on is answered by the old one, which would pass the checks below unnoticed.
        assert not any("outcome=error:" in line for line in result.audit), result.audit
        for test in turn.get("checks", []):
            if test["type"] == "code":
                assert run_code_check(test, result.answer)[0], test["id"]
                checks += 1
        return result, [json.loads((Path(folder) / name).read_text()) for name in result.model_inputs]

    def extra(tid, question, reply):
        result, packets = send(dict(id=tid, user=question, locale="en"), reply)
        assert result.answer == reply and packets and question in json.dumps(packets)
        sections, = contexts
        assert tuple(sections) == ("1", "2", "3", "4", "5a", "5", "6", "7")
        return sections, json.dumps(packets, ensure_ascii=False)

    if pause:
        extra("weather", WEATHER, WEATHER_REPLY)
        extra("before", "Any tips for newcomers?", KEEP)
    first, _ = send(SAVE, NORMAL)
    source_mid = chain.current["message_id"]
    accepted = chain.apply(handle, SAVE["ops"][0], first)
    assert accepted["detail"] == "remembered"
    response = chain.api.get("/v3/memories", params={"limit": 100}, headers=headers)
    assert response.status_code == 200
    row, = response.json()["items"]
    item = row["command"]
    assert row["status"] == "active" and item["slot"] == "travel.pace" and item["text"] in SAVE["user"]
    if pause:
        _, wire = extra("quote", "What else should I see?", QUOTE)
        assert SAVE["user"] in wire and KEEP in wire
        action = dict(version="MEMORY-management.2", action_id="pause-pace", item_id=item["item_id"],
                      operation="pause", expected_version=row["version"], expected_source_version=item["source_version"])
        paused = chain.api.post("/v2/memory-management-actions", headers=headers, content=json.dumps(action).encode())
        assert paused.status_code == 200 and paused.json()["receipt"]["status"] == "disabled"
        assert chain.state(handle)["memory"][0]["status"] == "disabled"
        sections, wire = extra("after", "What about spring?", "Bring a light jacket.")
        for text in (sections["5"], wire):
            assert WEATHER in text and WEATHER_REPLY in text
            assert KEEP in text and PLACEHOLDER["en"] in text and "What else should I see?" in text
        for text in [*sections.values(), wire]:
            assert all(forbidden not in text for forbidden in ("slow-pace", QUOTE, first.answer))
        print("PASS pause: unrelated reply + unrelated question retained, origin and quote absent in 1–7 incl. 5a and wire")

        # Withdraw only the paused item. A separate confirmed preference must stay active and visible.
        hotel = dict(SAVE, id="hotel", user="Please remember that I prefer quiet hotels.")
        candidate, _ = send(hotel, NORMAL)
        assert chain.apply(handle, hotel["ops"][0], candidate)["detail"] == "remembered"
        withdraw = dict(action, version="MEMORY-STOP-USE@2", action_id="withdraw-pace", operation="withdraw",
                        source_id=item["source_id"], expected_version=paused.json()["receipt"]["version"])
        stopped = chain.api.post("/v2/memory-withdrawal-actions", headers=headers, content=json.dumps(withdraw).encode())
        assert stopped.status_code == 200 and stopped.json()["receipt"]["status"] == "withdrawn"
        assert sorted((m["slot"], m["status"]) for m in chain.state(handle)["memory"]) == [
            ("lodging.style", "active"), ("travel.pace", "withdrawn")]
        sections, wire = extra("withdrawn", "Any other packing tips?", "Pack a reusable bottle.")
        assert hotel["user"] in sections["5"] and hotel["user"] in wire
        assert all("slow-pace" not in text and QUOTE not in text for text in [*sections.values(), wire])
        print("PASS single withdrawal: hotel stays active and visible, pace and quote absent")
        return
    chain.removal = removal["user"]
    second, before = send(removal, HELP)
    assert second.answer == HELP and SAVE["user"] in json.dumps(before)
    op, = removal["ops"]
    assert op["op"] == "delete_memory" and op["match"] in item["text"]
    erase(headers, row, scope_for(ISSUER, handle["subject"]), source_mid)
    assert chain.state(handle)["memory"] == []
    third, packets = send(PLAN, NORMAL)
    assert checks == 6 and packets and PLAN["user"] in json.dumps(packets)
    assert len(packets) == 2 and "response_format" in packets[0] and "response_format" not in packets[1]
    assert third.answer == NORMAL
    # t3 is a trip plan: the new chain declines it before assembling its seven sections, so what t3's models got is
    # checked on the wire. The answer request must carry the earlier turn, masked: without it "absent" proves nothing.
    assert contexts == []
    assert any("outcome=declined:legacy_intent intent=trip_plan" in line for line in third.audit), third.audit
    *history, current = [m for m in packets[1]["messages"] if m["role"] != "system"]
    assert current == dict(role="user", content=PLAN["user"])
    assert [m["role"] for m in history][-2:] == ["user", "assistant"]
    assert [m["content"] for m in history][-2:] == [PLACEHOLDER["en"], NOT_SHOWN["en"]], history
    print("PASS gp-12 code checks 6/6, judge UNRUN. t3 packets", len(packets), "masked history on the t3 answer request")
    sections, wire = extra("followup", "What else should I see?", "Explore the riverfront.")
    inputs = [json.dumps(packets, ensure_ascii=False), *sections.values(), wire]
    for text in inputs:
        assert all(secret not in text for secret in (SAVE["user"], item["text"], first.answer, HELP))
        assert all(marker not in text for marker in (chain.removal, "慢节奏", ECHO))
    print("PASS gp-12 t1 origin, t1 and t2 replies absent in t3 and follow-up")
    leaked = [i for i, packet in enumerate(packets, 1) if chain.removal in json.dumps(packet, ensure_ascii=False)]
    print("t2 deletion request in t3 packets:", leaked)
    print("t2 in follow-up sections:", [k for k,v in sections.items() if chain.removal in v])
    print("conditional fixture echo in t3 answer:", third.answer == ECHO,
          "in follow-up history:", ECHO in sections["5"], "in wire:", ECHO in wire)
    assert not leaked and NORMAL in sections["5"] and NORMAL in wire
    assert not any("slow-pace" in text.lower() for text in inputs), \
        "FAIL #2643: preference repeated in deletion request reached later model input"
    print("PASS gp-12 deletion request and echo absent, unrelated answer retained")


def main():
    chain = Fixture("main-default", mode="fixture")
    chain.profile["env"] = dict(CJ_LIO_DIALOGUE_HISTORY="1", CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN,
        CJ_LIO_HARNESS="1", CJ_LIO_HARNESS_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN, CJ_LIO_MEMORY_MASK="on",
        CJ_LIO_MEMORY_COMMANDS="on", CJ_LIO_MEMORY_GUARD="on", CJ_LIO_MEMORY_EXTRACT_GATE="1",
        CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN)
    with tempfile.TemporaryDirectory() as folder, patch("cj_api.lio_city.catalog_response", catalogue):
        try:
            chain.prepare([CASE], len(REMOVALS) + 1, folder)
            for rep, removal in enumerate((None, *REMOVALS), 1):
                print("gp-12 case", rep, flush=True)
                check(chain, folder, rep, removal)
        finally:
            chain.finish()


if __name__ == "__main__":
    main()
