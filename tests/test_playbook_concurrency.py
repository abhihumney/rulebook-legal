"""Serialized Playbook writes and optimistic revisions (review #3).

The review reproduced a lost update where two concurrent lock PATCH
requests both returned 200 but only one change survived. These tests use
barrier-injected load hooks to force overlap, and assert that the shared
write lock plus Playbook revision check make the stale writer get 409.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from conftest import build_synthetic_docx
from fastapi.testclient import TestClient

from rulebook.api.context import ApiContext
from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.models import Playbook, PlaybookRule
from rulebook.playbook.store import (
    load_playbook,
    playbook_write_lock,
    save_playbook,
)


def _make_client(tmp_path: Path) -> tuple[TestClient, Path]:
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(
        Playbook(
            name="Synthetic Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30 from invoice date.",
                ),
                PlaybookRule(
                    clause_id="ip_ownership",
                    title="IP Ownership",
                    lock_state="approved",
                    preferred_position="Provider retains all Platform IP.",
                ),
            ],
        ),
        pb_path,
    )
    api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None),
        llm_factory=lambda: None,
    )
    return TestClient(api), pb_path


def _rule(clause_id: str, title: str) -> dict[str, Any]:
    return {
        "clause_id": clause_id,
        "title": title,
        "our_role": "vendor",
        "lock_state": "draft",
        "preferred_position": "Synthetic position.",
        "standard_language": "",
        "acceptable_range": [],
        "walk_away_red_lines": [],
        "surgical_exemplars": [],
        "precedents": [],
    }


def test_playbook_write_lock_serializes_load_modify_save_with_barrier(tmp_path: Path) -> None:
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(Playbook(name="Synthetic", rules=[]), pb_path)
    barrier = threading.Barrier(6)
    failures: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            barrier.wait(timeout=10)
            # Each worker holds the shared write lock around its entire
            # load -> modify -> save sequence.
            with playbook_write_lock(pb_path).hold():
                playbook = load_playbook(pb_path)
                playbook.rules.append(
                    PlaybookRule(
                        clause_id=f"concurrent_{index}",
                        title=f"Concurrent {index}",
                        preferred_position="Serialized update.",
                    )
                )
                save_playbook(playbook, pb_path)
        except BaseException as exc:  # noqa: BLE001 - surfaced through failures
            failures.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert failures == []
    final = load_playbook(pb_path)
    assert {r.clause_id for r in final.rules} == {f"concurrent_{i}" for i in range(6)}


def test_concurrent_rule_creates_do_not_lose_each_other(tmp_path: Path, monkeypatch) -> None:
    client, pb_path = _make_client(tmp_path)
    import rulebook.api.routers.playbook as playbook_router

    real_load = playbook_router._load_or_default_playbook
    load_barrier = threading.Barrier(2)

    def synchronized_load(path: Path) -> Playbook:
        playbook = real_load(path)
        with suppress(threading.BrokenBarrierError):
            load_barrier.wait(timeout=0.5)
        return playbook

    monkeypatch.setattr(playbook_router, "_load_or_default_playbook", synchronized_load)
    start_barrier = threading.Barrier(2)
    responses: list[Any] = []
    results_lock = threading.Lock()

    def create(rule: dict[str, Any]) -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            response = thread_client.post("/api/playbook/rules", json=rule)
            with results_lock:
                responses.append(response)

    threads = [
        threading.Thread(target=create, args=(_rule("publicity", "Publicity"),)),
        threading.Thread(target=create, args=(_rule("audit_rights", "Audit Rights"),)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert sorted(r.status_code for r in responses) == [200, 200]
    final_ids = {r.clause_id for r in load_playbook(pb_path).rules}
    assert {"publicity", "audit_rights"} <= final_ids


def test_stale_concurrent_lock_patch_returns_409_not_lossy_200(tmp_path: Path, monkeypatch) -> None:
    client, pb_path = _make_client(tmp_path)
    get_res = client.get("/api/playbook")
    assert get_res.status_code == 200
    revision = get_res.json()["revision"]
    assert revision
    assert get_res.headers["etag"].strip('"') == revision

    import rulebook.api.routers.playbook as playbook_router

    real_load = playbook_router._load_or_default_playbook
    load_barrier = threading.Barrier(2)

    def synchronized_load(path: Path) -> Playbook:
        playbook = real_load(path)
        with suppress(threading.BrokenBarrierError):
            load_barrier.wait(timeout=0.5)
        return playbook

    monkeypatch.setattr(playbook_router, "_load_or_default_playbook", synchronized_load)
    start_barrier = threading.Barrier(2)
    responses: list[Any] = []
    results_lock = threading.Lock()

    def patch_lock(next_state: str) -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            response = thread_client.patch(
                "/api/playbook/rules/payment_terms/lock",
                json={"lock_state": next_state},
                headers={"If-Match": f'"{revision}"'},
            )
            with results_lock:
                responses.append((next_state, response))

    threads = [
        threading.Thread(target=patch_lock, args=("draft",)),
        threading.Thread(target=patch_lock, args=("locked",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    statuses = sorted(response.status_code for _state, response in responses)
    assert statuses == [200, 409], [(s, r.text) for s, r in responses]
    assert load_playbook(pb_path).rules[0].lock_state in {"draft", "locked"}
    # The winning response carries the next revision, so a retry can be safe.
    winner = next(response for _state, response in responses if response.status_code == 200)
    assert winner.json()["playbook_revision"]
    assert winner.json()["playbook_revision"] != revision


def test_stale_sequential_edit_returns_409_and_does_not_overwrite(tmp_path: Path) -> None:
    client, pb_path = _make_client(tmp_path)
    first_revision = client.get("/api/playbook").json()["revision"]
    ok = client.patch(
        "/api/playbook/rules/payment_terms/lock",
        json={"lock_state": "approved"},
        headers={"If-Match": f'"{first_revision}"'},
    )
    assert ok.status_code == 200
    # A second tab still holding the old revision must not overwrite.
    stale = client.put(
        "/api/playbook/rules/payment_terms",
        json={
            "title": "Payment Terms",
            "our_role": "vendor",
            "lock_state": "draft",
            "preferred_position": "Stale tab overwrite attempt.",
        },
        headers={"If-Match": f'"{first_revision}"'},
    )
    assert stale.status_code == 409
    assert "changed since" in stale.json()["detail"].lower()
    saved = next(r for r in load_playbook(pb_path).rules if r.clause_id == "payment_terms")
    assert saved.preferred_position == "Net 30 from invoice date."


def test_template_enrichment_and_rule_create_serialize(tmp_path: Path, monkeypatch) -> None:
    client, pb_path = _make_client(tmp_path)
    import rulebook.api.routers.playbook as playbook_router
    import rulebook.api.routers.templates as templates_router

    real_pb_load = playbook_router._load_or_default_playbook
    real_tpl_load = templates_router.load_playbook
    load_barrier = threading.Barrier(2)

    def wait_for_other_loader(barrier: threading.Barrier) -> None:
        with suppress(threading.BrokenBarrierError):
            barrier.wait(timeout=0.5)

    def synced_pb_load(path: Path) -> Playbook:
        playbook = real_pb_load(path)
        wait_for_other_loader(load_barrier)
        return playbook

    def synced_tpl_load(path: Path) -> Playbook:
        playbook = real_tpl_load(path)
        wait_for_other_loader(load_barrier)
        return playbook

    monkeypatch.setattr(playbook_router, "_load_or_default_playbook", synced_pb_load)
    monkeypatch.setattr(templates_router, "load_playbook", synced_tpl_load)
    start_barrier = threading.Barrier(2)
    template_doc = tmp_path / "Synthetic_Template.docx"
    build_synthetic_docx(
        template_doc,
        [
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days."
            }
        ],
    )
    responses: list[Any] = []
    results_lock = threading.Lock()

    def create_rule() -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            response = thread_client.post(
                "/api/playbook/rules", json=_rule("publicity", "Publicity")
            )
            with results_lock:
                responses.append(response)

    def upload_template() -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            with template_doc.open("rb") as fh:
                response = thread_client.post(
                    "/api/templates/upload",
                    files={
                        "file": (
                            template_doc.name,
                            fh,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                    data={"name": "Synthetic Template", "our_role": "vendor"},
                )
            with results_lock:
                responses.append(response)

    threads = [
        threading.Thread(target=create_rule),
        threading.Thread(target=upload_template),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(r.status_code for r in responses) == [200, 200]
    final = load_playbook(pb_path)
    by_id = {r.clause_id: r for r in final.rules}
    assert "publicity" in by_id
    assert by_id["payment_terms"].standard_language.strip() != ""


def test_profile_update_and_rule_create_serialize(tmp_path: Path, monkeypatch) -> None:
    client, pb_path = _make_client(tmp_path)
    import rulebook.api.routers.onboarding as onboarding_router
    import rulebook.api.routers.playbook as playbook_router

    real_onboarding_load = onboarding_router._load_or_default_playbook
    real_playbook_load = playbook_router._load_or_default_playbook
    load_barrier = threading.Barrier(2)

    def sync_load(real_load: Any, path: Path) -> Playbook:
        playbook = real_load(path)
        with suppress(threading.BrokenBarrierError):
            load_barrier.wait(timeout=0.5)
        return playbook

    monkeypatch.setattr(
        onboarding_router,
        "_load_or_default_playbook",
        lambda path: sync_load(real_onboarding_load, path),
    )
    monkeypatch.setattr(
        playbook_router,
        "_load_or_default_playbook",
        lambda path: sync_load(real_playbook_load, path),
    )
    profile = client.get("/api/onboarding/profile").json()["profile"]
    profile.update({"company_legal_name": "Synthetic Co", "apply_to_playbook": True})
    start_barrier = threading.Barrier(2)
    responses: list[Any] = []
    results_lock = threading.Lock()

    def create_rule() -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            response = thread_client.post(
                "/api/playbook/rules", json=_rule("synthetic_custom_rule", "Synthetic Custom Rule")
            )
            with results_lock:
                responses.append(response)

    def update_profile() -> None:
        with TestClient(client.app) as thread_client:
            start_barrier.wait(timeout=10)
            response = thread_client.put("/api/onboarding/profile", json=profile)
            with results_lock:
                responses.append(response)

    threads = [
        threading.Thread(target=create_rule),
        threading.Thread(target=update_profile),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(r.status_code for r in responses) == [200, 200]
    final = load_playbook(pb_path)
    assert {r.clause_id for r in final.rules} >= {
        "synthetic_custom_rule",
        "limitation_of_liability",
    }


def test_every_playbook_mutation_path_uses_the_shared_write_lock(
    tmp_path: Path, monkeypatch
) -> None:
    client, _pb_path = _make_client(tmp_path)
    original = ApiContext.playbook_write
    entered = 0

    @contextmanager
    def counting(self: ApiContext):
        nonlocal entered
        entered += 1
        with original(self):
            yield

    monkeypatch.setattr(ApiContext, "playbook_write", counting)
    template_doc = tmp_path / "Lock_Check_Template.docx"
    build_synthetic_docx(
        template_doc,
        [
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days."
            }
        ],
    )

    after = entered
    assert (
        client.post("/api/playbook/rules", json=_rule("publicity", "Publicity")).status_code == 200
    )
    assert entered > after
    after = entered
    with template_doc.open("rb") as fh:
        tpl_response = client.post(
            "/api/templates/upload",
            files={
                "file": (
                    template_doc.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert tpl_response.status_code == 200, tpl_response.text
    assert entered > after
    after = entered
    profile = client.get("/api/onboarding/profile").json()["profile"]
    profile.update({"apply_to_playbook": True})
    assert client.put("/api/onboarding/profile", json=profile).status_code == 200
    assert entered > after
    after = entered
    assert client.post("/api/onboarding/complete").status_code == 200
    assert entered > after
