"""Browser flows against the built bundle (dist/) and the stand-in API. Needs Python Playwright.

node build.mjs && python e2e/flows.py [screenshot-dir]
"""

from __future__ import annotations

import functools
import json
import sys
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import standin_server  # noqa: E402

WEB, API = 5173, 8000
BASE = f"http://localhost:{WEB}"
KEYS = {"admin-test-key": "admin", "viewer-test-key": "viewer"}
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


handler, service = standin_server.build(KEYS, BASE)
standin_server.serve(functools.partial(Quiet, directory=str(HERE.parent / "dist")), WEB)
standin_server.serve(handler, API)

results: list[tuple[str, bool, str]] = []
page_errors: list[str] = []


def flow(name):
    def run(func):
        try:
            func()
            results.append((name, True, ""))
        except Exception as exc:  # report every flow, not only the first failure
            results.append((name, False, str(exc)[:600]))
        return func

    return run


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def go(page, route):
    page.goto(f"{BASE}/#/{route}")


def sign_in(page, key):
    page.goto(BASE)
    page.get_by_label("API key").fill(key)
    page.get_by_role("button", name="Connect").click()


with sync_playwright() as p:
    browser = p.chromium.launch()

    def new_page():
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("dialog", lambda d: d.dismiss())
        return page

    admin = new_page()

    @flow("wrong key is rejected, correct key signs in")
    def _():
        sign_in(admin, "nope")
        expect(admin.get_by_role("alert")).to_contain_text("invalid or missing API key")
        admin.get_by_label("API key").fill("admin-test-key")
        admin.get_by_role("button", name="Connect").click()
        expect(admin.get_by_role("heading", name="Dashboard")).to_be_visible()
        expect(admin.get_by_text("DEMO DATA", exact=True)).to_have_count(0)

    @flow("empty state, then import samples through the real service")
    def _():
        go(admin, "inbox")
        expect(admin.get_by_text("No matching email")).to_be_visible()
        admin.get_by_role("button", name="Import synthetic samples").click()
        expect(admin.get_by_text("Samples: 7 imported")).to_be_visible()
        expect(admin.get_by_text("7 shown of 7")).to_be_visible()

    @flow("search and server-side filters")
    def _():
        admin.get_by_label("Search").fill("lottery")
        expect(admin.get_by_text("1 shown of 7")).to_be_visible()
        admin.get_by_label("Search").fill("")
        admin.get_by_label("Category").select_option("complaint")
        expect(admin.get_by_text("1 shown of 1")).to_be_visible()
        admin.locator(".mail a").first.click()
        expect(admin.get_by_role("heading", name="Reply drafts")).to_be_visible()
        shot(admin, "inbox")

    @flow("email content renders as text and spam gets no draft button")
    def _():
        go(admin, "inbox")
        admin.get_by_label("Category").select_option("spam")
        admin.locator(".mail a").first.click()
        expect(admin.locator(".mail-body")).to_contain_text("click here")
        expect(admin.locator(".mail-body script, .mail-body a")).to_have_count(0)
        expect(admin.get_by_role("button", name="Generate reply draft")).to_have_count(0)

    @flow("AI analysis shows the mock label and extracted fields")
    def _():
        go(admin, "analysis")
        admin.locator(".mail a", has_text="complaint").first.click()
        expect(admin.get_by_text("Deterministic English keyword rules")).to_be_visible()
        expect(admin.get_by_role("heading", name="Extracted entities")).to_be_visible()
        shot(admin, "analysis")

    @flow("revise, approve and send are separate, confirmed steps")
    def _():
        go(admin, "approvals")
        admin.locator(".mail a").first.click()
        body = admin.get_by_label("Body")
        expect(admin.get_by_role("button", name="Send…")).to_have_count(0)
        body.fill("Thank you for your message. We are looking into it.")
        expect(admin.get_by_role("button", name="Approve", exact=True)).to_be_disabled()
        admin.get_by_role("button", name="Save revision").click()
        expect(admin.get_by_text("Revision saved")).to_be_visible()
        approve = admin.get_by_role("button", name="Approve", exact=True)
        acknowledge = admin.get_by_label("I have checked these warnings")
        if acknowledge.count():
            expect(approve).to_be_disabled()
            acknowledge.check()
        shot(admin, "approvals")
        approve.click()
        expect(admin.get_by_text("Nothing has been sent yet")).to_be_visible()
        admin.get_by_role("button", name="Send…").click()
        expect(admin.get_by_role("dialog")).to_contain_text("does not report which sender")
        admin.get_by_role("dialog").get_by_role("button", name="Send now").click()
        expect(admin.get_by_text("via transport “dry-run”")).to_be_visible()

    @flow("stale version gives a conflict and reloads the stored draft")
    def _():
        go(admin, "approvals")
        admin.locator(".mail a").first.click()
        expect(admin.get_by_label("Body")).to_be_visible()
        draft_id = admin.url.rsplit("/", 1)[1]
        from mailflow.core.models import Draft
        from mailflow.core.security import Principal

        other = Principal("someone-else", "reviewer")
        current = service.get(Draft, draft_id, other)
        service.edit_draft(draft_id, current.version, other, body="Changed elsewhere.")
        admin.get_by_role("button", name="Reject", exact=True).click()
        admin.get_by_role("dialog").get_by_role("button", name="Reject draft").click()
        expect(admin.get_by_text("reload and retry")).to_be_visible()
        expect(admin.get_by_label("Body")).to_have_value("Changed elsewhere.")

    @flow("generate a new draft from the inbox and reject it")
    def _():
        go(admin, "inbox")
        admin.locator(".mail a", has_text="data export").first.click()
        admin.get_by_label("Tone").select_option("concise")
        admin.get_by_role("button", name="Generate reply draft").click()
        expect(admin.get_by_text("Draft created")).to_be_visible()
        go(admin, "drafts")
        admin.locator(".mail a").first.click()
        admin.get_by_role("button", name="Reject", exact=True).click()
        admin.get_by_role("dialog").get_by_role("button", name="Reject draft").click()
        expect(admin.get_by_text("Draft rejected.")).to_be_visible()

    @flow("follow-ups: validation, create, complete, sweep")
    def _():
        go(admin, "tasks")
        admin.get_by_role("button", name="Add follow-up").click()
        expect(admin.get_by_text("Choose the email")).to_be_visible()
        admin.get_by_role("combobox", name="Email").select_option(index=1)
        admin.get_by_label("Title").fill("E2E manual task")
        admin.get_by_label("Due (your local time)").fill("2030-01-02T10:30")
        admin.get_by_role("button", name="Add follow-up").click()
        expect(admin.get_by_text("Follow-up created.")).to_be_visible()
        admin.get_by_role("button", name="Complete E2E manual task").click()
        expect(admin.get_by_text("Marked complete.")).to_be_visible()
        admin.get_by_role("button", name="Run reminder sweep…").click()
        admin.get_by_role("dialog").get_by_role("button", name="Run sweep").click()
        expect(admin.get_by_text("Sweep:")).to_be_visible()
        shot(admin, "tasks")

    @flow("dashboard and analytics reflect server data")
    def _():
        go(admin, "dashboard")
        expect(admin.get_by_role("list", name="Emails by category")).to_be_visible()
        expect(admin.get_by_text("Send succeeded").first).to_be_visible()
        shot(admin, "dashboard")
        go(admin, "analytics")
        expect(admin.get_by_text("not available")).to_be_visible()
        shot(admin, "analytics")

    @flow("rules: create, disable, export accepted by the real RuleEngine")
    def _():
        go(admin, "rules")
        admin.get_by_role("button", name="New rule").click()
        admin.get_by_role("button", name="Save to draft").click()
        expect(admin.get_by_text("Every rule needs a name.")).to_be_visible()
        admin.get_by_label("Rule name").fill("e2e-rule")
        admin.get_by_role("group", name="Category").get_by_label("sales").check()
        admin.get_by_label("Queue").fill("vip")
        admin.get_by_role("button", name="Save to draft").click()
        admin.get_by_label("Enable spam-quarantine").uncheck()
        expect(admin.get_by_text("Differs from server")).to_be_visible()
        shot(admin, "rules")
        with admin.expect_download() as download:
            admin.get_by_role("button", name="Export rules.json").click()
        exported = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
        from mailflow.core.rules import RuleEngine

        RuleEngine(exported)
        names = [r["name"] for r in exported["rules"]]
        assert "e2e-rule" in names and "spam-quarantine" not in names, names
        assert len(service.rules.rules) == 11, "server rules must be untouched"

    @flow("settings show no credentials")
    def _():
        go(admin, "settings")
        expect(admin.get_by_text("Not reported by API").first).to_be_visible()
        assert "admin-test-key" not in admin.content()
        shot(admin, "settings")

    @flow("viewer sees no write controls or audit log")
    def _():
        page = new_page()
        sign_in(page, "viewer-test-key")
        expect(page.get_by_text("Audit log requires the admin role")).to_be_visible()
        go(page, "inbox")
        expect(page.get_by_role("button", name="Import synthetic samples")).to_have_count(0)
        go(page, "approvals")
        expect(page.get_by_text("cannot approve or send")).to_be_visible()
        page.locator(".mail a").first.click()
        expect(page.get_by_label("Body")).to_have_attribute("readonly", "")
        for name in ("Approve", "Reject", "Save revision"):
            expect(page.get_by_role("button", name=name, exact=True)).to_have_count(0)

    @flow("demo mode is labelled and makes no API request")
    def _():
        page = new_page()
        calls: list[str] = []
        page.on("request", lambda r: calls.append(r.url) if f":{API}" in r.url else None)
        page.goto(BASE)
        page.get_by_role("button", name="Explore with demo data").click()
        expect(page.get_by_text("DEMO DATA", exact=True)).to_be_visible()
        shot(page, "demo-dashboard")
        for route in ("inbox", "approvals", "tasks", "analytics", "rules", "settings"):
            go(page, route)
            expect(page.get_by_text("DEMO DATA", exact=True)).to_be_visible()
        assert not calls, calls

    @flow("narrow screen has no horizontal page scroll")
    def _():
        admin.set_viewport_size({"width": 375, "height": 800})
        wide = []
        for route in (
            "dashboard",
            "inbox",
            "analysis",
            "rules",
            "drafts",
            "approvals",
            "tasks",
            "analytics",
            "settings",
        ):
            go(admin, route)
            admin.wait_for_timeout(250)
            extra = admin.evaluate("document.documentElement.scrollWidth - innerWidth")
            if extra > 1:
                wide.append((route, extra))
        go(admin, "dashboard")
        admin.wait_for_timeout(250)
        shot(admin, "mobile-dashboard")
        assert not wide, wide

    @flow("unreachable API shows an error")
    def _():
        page = new_page()
        page.goto(BASE)
        page.get_by_label("API address").fill("http://localhost:9")
        page.get_by_label("API key").fill("x")
        page.get_by_role("button", name="Connect").click()
        expect(page.get_by_role("alert")).to_contain_text("Could not reach the API")

    browser.close()

for name, ok, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f"\n     {detail}" if detail else ""))
print(f"{sum(r[1] for r in results)}/{len(results)} flows passed; page errors: {page_errors}")
sys.exit(0 if all(r[1] for r in results) and not page_errors else 1)
