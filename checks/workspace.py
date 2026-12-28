"""Run E2E and load tests on a fresh loopback instance. No user DB or cloud calls."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from model_fixture import provider
from playwright.sync_api import expect, sync_playwright


@contextmanager
def instance(model_url="", *, database_env=None):
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "SQLITE_PATH": str(Path(temp) / "test.db"),
            "RELAY_ENV": "development",
            "ALLOW_REGISTRATION": "1",
            "ALLOWED_HOSTS": "127.0.0.1",
            "PGHOST": "",
            "RELAY_COMPATIBLE_URL": model_url,
            "RELAY_EMBED_MODEL": "",
            **(database_env or {}),
        }
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput", "--verbosity", "0"],
            env=env,
            check=True,
        )
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "relay.asgi:application",
                "--port",
                str(port),
                "--lifespan",
                "off",
                "--no-access-log",
            ],
            env=env,
            stderr=subprocess.DEVNULL,
        )
        try:
            with httpx.Client(trust_env=False) as client:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("Test server exited")
                    try:
                        client.get(url + "/healthz", timeout=0.25).raise_for_status()
                        break
                    except httpx.TransportError:
                        time.sleep(0.1)
                yield url, proc.pid
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def browser_test(url, engine, width):
    Path(".local").mkdir(exist_ok=True)
    browser = engine.launch()
    page = browser.new_page(viewport={"width": width, "height": 820})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(6000)

    def shot(label):
        page.screenshot(path=f".local/{width}-{label}.png")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    try:
        page.goto(url)
        page.locator("input").first.wait_for()
        if page.get_by_role("heading", name="Sign in to Relay").count():
            page.get_by_role("button", name="Create account").click()
        shot("auth")
        page.get_by_label("Username").fill("reader" + str(width))
        page.locator("input[type=password]").fill(secrets.token_urlsafe(20))
        page.locator("form").get_by_role("button", name="Create account").click()
        page.locator("textarea").wait_for()
        page.evaluate("document.fonts.ready")
        expect(page.locator(".welcome")).to_contain_text("your own local model or API key")
        shot("workspace")
        page.locator("textarea").fill("Calculate (128 + 47) * 12 and tell me UTC time")
        page.get_by_role("button", name="Send message").click()
        expect(page.get_by_text("2100", exact=True)).to_be_visible()
        expect(page.get_by_text("UTC time", exact=False).last).to_be_visible()
        page.get_by_role("button", name="Download Markdown").wait_for()
        shot("chat")
        with page.expect_download() as download:
            page.get_by_role("button", name="Download Markdown").click()
        assert "2100" in download.value.path().read_text(encoding="utf8")
        if width < 700:
            page.get_by_role("button", name="Open navigation").click()
        page.get_by_role("button", name="MCP servers", exact=True).click()
        page.get_by_role("button", name="Test", exact=True).click()
        page.get_by_text("calculate", exact=True).first.wait_for()
        shot("servers")
        page.keyboard.press("Escape")
        if width < 700:
            page.get_by_role("button", name="Open navigation").click()
        settings = page.get_by_role("button", name="Settings", exact=True)

        def section(name):
            page.get_by_role("dialog").get_by_role("button", name=name, exact=True).click()

        settings.click()
        shot("settings")
        section("Appearance")
        page.get_by_label("Chat text size").select_option("large")
        page.get_by_label("Conversation width").select_option("wide")
        page.get_by_label("Show prompt shortcuts").uncheck()
        page.get_by_label("Dark mode").check()
        expect(page.locator(".shell")).to_have_attribute("data-size", "large")
        expect(page.locator(".shell")).to_have_attribute("data-width", "wide")
        section("How to use")
        expect(page.get_by_text("Add a local model", exact=True)).to_be_visible()
        page.get_by_text("Import a model downloaded in your browser", exact=True).click()
        page.get_by_text("Get quicker replies", exact=True).click()
        expect(page.locator(".guide")).to_contain_text("Use lower reasoning effort")
        expect(page.locator(".guide")).not_to_contain_text("Gemini")
        shot("guide")
        section("Appearance")
        page.get_by_label("Dark mode").uncheck()
        section("Memory")
        page.get_by_label("Use saved memories in chats").check()
        page.get_by_label("Keep memories for (days)").fill("45")
        page.get_by_role("button", name="Save memory settings").click()
        expect(page.get_by_text("Saved.", exact=True)).to_be_visible()
        prefs = page.request.get(url + "/api/state").json()["preferences"]
        assert prefs == {"memory": True, "retention": 45}
        if width > 700:
            section("Models")
            page.get_by_role("button", name="Add model", exact=True).click()
            page.locator('select[name="provider"]').select_option("compatible")
            page.locator('input[name="model"]').fill("controlled-test")
            page.locator('input[name="name"]').fill("Fixture")
            page.get_by_role("button", name="Save model").click()
            page.get_by_text("Fixture", exact=True).last.wait_for(state="attached")
            section("Chat")
            page.get_by_label("Startup model").select_option(label="Fixture")
            page.keyboard.press("Escape")
            page.reload()
            expect(page.get_by_label("Model", exact=True).locator("option:checked")).to_have_text(
                "Fixture"
            )
            dialogs = []

            def dismiss(dialog):
                dialogs.append(dialog.message)
                dialog.dismiss()

            page.on("dialog", dismiss)
            page.locator("textarea").fill("What time is it in UTC?")
            page.get_by_role("button", name="Send message").click()
            expect(page.locator("article").last).to_contain_text("UTC time")
            page.locator("textarea").fill("Use a tool to multiply seven and eight")
            page.get_by_role("button", name="Send message").click()
            expect(page.get_by_text("Verified result is 56.", exact=True)).to_be_visible()
            shot("model")
            settings.click()
            section("Chat")
            page.get_by_label("Let models use tools").uncheck()
            page.get_by_label("Send with Enter").uncheck()
            page.get_by_label("Show response details").uncheck()
            page.keyboard.press("Escape")
            page.locator("textarea").fill("Reply without tools")
            page.locator("textarea").press("Enter")
            expect(page.locator("textarea")).to_have_value("Reply without tools\n")
            page.locator("textarea").press("Control+Enter")
            expect(page.get_by_text("Text chat ready.", exact=True)).to_be_visible()
            page.locator("textarea").fill("Simulate provider failure")
            # Streamed text can be visible before the final event unlocks the composer.
            expect(page.get_by_role("button", name="Send message")).to_be_enabled()
            page.locator("textarea").press("Control+Enter")
            expect(page.get_by_role("alert")).to_contain_text("HTTP 500")
            expect(page.locator("article").last).to_contain_text("HTTP 500")
            expect(page.locator("textarea")).to_have_value("Simulate provider failure")
            page.locator("textarea").fill("Simulate daily quota")
            page.get_by_role("button", name="Send message").click()
            expect(page.get_by_role("alert")).to_contain_text("Daily quota")
            expect(page.locator("textarea")).to_have_value("Simulate daily quota")
            assert not dialogs
            expect(page.locator("article details")).to_have_count(0)
            settings.click()
            section("Chat")
            page.get_by_label("Confirm each send").check()
            page.reload()
            page.locator("textarea").fill("Keep draft")
            page.get_by_role("button", name="Send message").click()
            assert len(dialogs) == 1 and "controlled-test" in dialogs[0]
            expect(page.locator("textarea")).to_have_value("Keep draft")
            # Exercise discovery without contacting a hosted API or storing a real credential.
            page.get_by_role("button", name="Settings", exact=True).click()
            page.get_by_role("button", name="Add model", exact=True).click()
            fake_key = secrets.token_urlsafe(28)

            def catalog(route):
                payload = route.request.post_data_json
                if "key_source" in payload:
                    assert set(payload) == {"key_source"}
                    assert set(payload["key_source"]) == {"id", "revision"}
                    assert fake_key not in route.request.post_data
                else:
                    assert payload == {"provider": "openai", "key": fake_key}
                route.fulfill(
                    json={
                        "models": ["gpt-5.4-mini", "gpt-test", "gpt-other"],
                        "recommended": "gpt-5.4-mini",
                    }
                )

            page.route("**/api/models", catalog)
            page.locator('input[name="key"]').fill(fake_key)
            page.get_by_role("button", name="Connect", exact=True).click()
            expect(page.locator('select[name="model"]')).to_have_value("gpt-5.4-mini")
            page.get_by_role("button", name="Save model", exact=True).click()
            expect(page.get_by_role("button", name="Edit OpenAI gpt-5.4-mini")).to_be_visible()
            state = page.request.get(url + "/api/state")
            assert state.ok and fake_key not in state.text()
            assert any(p["provider"] == "openai" and p["has_key"] for p in state.json()["profiles"])
            page.get_by_role("button", name="Browse models with this key").click()
            expect(page.locator('input[name="key"]')).to_have_count(0)
            page.locator('select[name="model"]').select_option("gpt-other")
            page.get_by_role("button", name="Save model", exact=True).click()
            expect(page.get_by_role("button", name="Edit OpenAI gpt-other")).to_be_visible()
            state = page.request.get(url + "/api/state")
            assert fake_key not in state.text()
            other = next(p for p in state.json()["profiles"] if p["model"] == "gpt-other")
            assert other["has_key"]
            page.keyboard.press("Escape")
            picker = page.get_by_label("Model", exact=True)
            picker.select_option(str(other["id"]))
            picker.select_option("browse")
            expect(page.locator('select[name="model"] option:enabled')).to_have_count(3)
            page.get_by_role("button", name="Back", exact=True).click()
            page.get_by_role("button", name="Edit Fixture", exact=True).click()
            page.locator('input[name="model"]').fill("changed-model")
            page.get_by_role("button", name="Save model").click()
            section("Chat")
            expect(page.get_by_label("Startup model")).to_have_value("local")
            page.reload()
            expect(page.get_by_label("Model", exact=True)).to_have_value("local")
        assert not errors, errors
        print(f"{engine.name} {width}px passed")
    except Exception:
        print(ascii(page.locator("body").inner_text()[:1100]), errors)
        shot("failure")
        raise
    finally:
        browser.close()


if __name__ == "__main__":
    with provider() as endpoint, instance(endpoint) as (origin, _), sync_playwright() as p:
        browser_test(origin, p.chromium, 1280)
        browser_test(origin, p.firefox, 390)
