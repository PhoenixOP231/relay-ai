"""Opt-in Windows test using the isolated relay_checks database and a real local model."""

import json
import secrets
import tempfile
from pathlib import Path

import psycopg
from native import launch_url, pg_env, start_postgres
from playwright.sync_api import expect, sync_playwright
from workspace import instance


def verify_desktop():
    with tempfile.TemporaryDirectory() as directory:
        env = {"RELAY_DESKTOP_DIR": directory, "RELAY_OLLAMA_URL": "http://127.0.0.1:11434/v1"}
        with instance(database_env=env) as (origin, _), sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            dialogs = []

            def reject(dialog):
                dialogs.append(dialog.message)
                dialog.dismiss()

            page.on("dialog", reject)
            page.goto(launch_url(origin, Path(directory)))
            model = page.get_by_label("Model", exact=True)
            expect(model).to_have_value("local")
            expect(page.locator("textarea")).to_be_focused()
            assert page.url == origin + "/"
            page.locator("textarea").fill("Calculate 1487 * 93")
            page.get_by_role("button", name="Send message").click()
            expect(page.get_by_text("138291", exact=True)).to_be_visible()
            assert not dialogs, dialogs
            page.context.clear_cookies()
            page.goto(launch_url(origin, Path(directory)))
            expect(model).to_have_value("local")
            page.get_by_role("button", name="Calculate 1487").first.click()
            expect(page.get_by_role("button", name="Download Markdown")).to_be_visible()
            page.screenshot(path=".local/desktop-check.png")
            browser.close()
            print("Desktop launch, Tools only, and workspace recovery passed")


def verify():
    start_postgres()
    env = pg_env("relay_checks")
    username = "check_" + secrets.token_hex(5)
    with instance(database_env=env) as (origin, _), sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(15000)
        page.goto(origin)
        page.locator("input").first.wait_for()
        if page.get_by_role("heading", name="Sign in to Relay").count():
            page.get_by_role("button", name="Create account").click()
        page.get_by_label("Username").fill(username)
        page.locator("input[type=password]").fill(secrets.token_urlsafe(24))
        page.locator("form").get_by_role("button", name="Create account").click()
        page.get_by_role("button", name="Settings", exact=True).click()
        page.get_by_role("button", name="Add model", exact=True).click()
        page.locator("select[name=provider]").select_option("ollama")
        page.get_by_role("button", name="Connect", exact=True).click()
        page.locator("select[name=model]").select_option("qwen3:1.7b")
        name = page.locator("input[name=name]").input_value()
        page.get_by_role("button", name="Save model", exact=True).click()
        page.get_by_role("button", name=f"Edit {name}", exact=True).wait_for()
        page.keyboard.press("Escape")
        page.get_by_label("Model", exact=True).select_option(label=name)
        dialogs = []

        def dismiss(dialog):
            dialogs.append(dialog.message)
            dialog.dismiss()

        page.on("dialog", dismiss)
        events, answer = verify_calculation(page)
        assert not dialogs, dialogs
        page.screenshot(path=".local/real-ollama.png")
        browser.close()
    with psycopg.connect(
        host=env["PGHOST"],
        port=env["PGPORT"],
        dbname=env["PGDATABASE"],
        user=env["PGUSER"],
        password=env["PGPASSWORD"],
    ) as db:
        row = db.execute(
            "SELECT status,answer,events FROM agent_run WHERE id=%s", (events[0]["run"],)
        ).fetchone()
        assert row and row[0] == "completed" and row[1] == answer and row[2][-1]["output"] > 0
        print("Verified PostgreSQL", db.info.server_version, "run", events[0]["run"])


def verify_calculation(page):
    page.locator("textarea").fill(
        "Use the calculate MCP tool to compute 1487 * 93. Call the tool, then report just the numeric result."
    )
    with page.expect_response(lambda r: r.url.endswith("/api/run"), timeout=30000) as http:
        page.get_by_role("button", name="Send message").click()
    response = http.value
    assert response.ok, response.status
    events = [json.loads(line) for line in response.text().splitlines()]
    for event in events:
        if event["type"] in {"tool", "error", "done"}:
            print(event, flush=True)
    answer = "".join(e["text"] for e in events if e["type"] == "delta")
    print("Answer", answer[:180])
    assert any(e.get("name") == "calculate" and e.get("status") == "success" for e in events)
    assert "138291" in answer.replace(",", "") and events[-1]["output"] > 0
    page.reload()
    page.get_by_role("button", name="Use the calculate MCP tool", exact=False).first.click()
    expect(page.get_by_role("button", name="Download Markdown")).to_be_visible()
    return events, answer


if __name__ == "__main__":
    verify_desktop()
    verify()
