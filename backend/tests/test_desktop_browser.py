"""Opt-in Chromium test. No listening sockets, live credentials or external API calls."""
import asyncio
import os
from pathlib import Path
import secrets
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select

from app.api.v1.router import api_v1_router
from app.core.database import AsyncSessionLocal, get_auth_db
from app.core.redis_cache import RedisCacheManager
from app.core.security import hash_password
from app.models.institution import Institution
from app.models.academic_year import AcademicYear
from app.models.timetable import TimetableVersion
from app.services.wizard_generation_provenance import build_period_config_snapshot
from app.models.user import User
from app.models.system_setting import SystemSetting


@pytest.mark.integration
@pytest.mark.asyncio
async def test_authenticated_desktop(tmp_path, monkeypatch):
    from playwright.async_api import async_playwright

    root = Path(__file__).resolve().parents[2]
    out = Path(os.environ.get("DESKTOP_TEST_OUTPUT", tmp_path)).resolve()
    out.mkdir(exist_ok=True, parents=True)
    subprocess.run(["node", "scripts/desktop-browser-bundle.cjs", str(out)],
                   cwd=root / "frontend", check=True, timeout=90)
    app = FastAPI()
    app.include_router(api_v1_router, prefix="/api/v1")

    async def auth_db():
        async with AsyncSessionLocal() as db:
            yield db

    app.dependency_overrides[get_auth_db] = auth_db
    monkeypatch.setattr(RedisCacheManager, "get_client", staticmethod(
        lambda: SimpleNamespace(get=AsyncMock(return_value=None))))
    email = "desktop@example.test"
    password = secrets.token_urlsafe(24)
    async with AsyncSessionLocal() as db:
        assert db.bind.dialect.name == "sqlite" and db.bind.url.database == ":memory:"
        db.add(User(email=email, role="SUPER_ADMIN", institution_id=1,
                    password_hash=hash_password(password), is_active=True))
        await db.commit()

    origin = "http://desktop.test"
    failures = []
    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client, async_playwright() as pw:
        assert (await client.get("/api/v1/dashboard/inventory")).status_code == 401
        login = await client.post("/api/v1/auth/login", json={"username": email, "password": password})
        assert login.status_code == 200
        browser = await pw.chromium.launch(channel="chrome" if os.name == "nt" else None)
        page = await browser.new_page(viewport={"width": 1440, "height": 960}, reduced_motion="reduce")
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: failures.append(str(error)[:180]))
        lock = asyncio.Lock()

        async def serve(route):
            req = route.request
            if not req.url.startswith(origin + "/"):
                await route.abort()
                return
            path = req.url[len(origin):]
            if path in ("/", "/onboarding"):
                await route.fulfill(content_type="text/html", body=(
                    '<!doctype html><html lang="en"><title>Desktop</title><link rel="stylesheet" href="/desktop.css">'
                    '<main id="root"></main><script src="/desktop.js"></script></html>'))
            elif path in ("/desktop.js", "/desktop.css"):
                await route.fulfill(path=out / path[1:])
            elif path.startswith("/api/v1/"):
                async with lock:
                    try:
                        response = await client.request(req.method, path, content=req.post_data_buffer,
                            headers={k: v for k, v in req.headers.items() if k in ("authorization", "content-type")})
                        if response.status_code >= 400:
                            failures.append((path.split("?")[0], response.status_code))
                        await route.fulfill(status=response.status_code, body=response.content,
                                            content_type=response.headers.get("content-type", "application/json"))
                    except Exception as exc:
                        failures.append((path.split("?")[0], type(exc).__name__, str(exc)[:100]))
                        await route.abort()
            else:
                await route.abort()

        await page.route("**/*", serve)
        try:
            await page.goto(origin + "/onboarding")
            await page.evaluate("token => window.start(token)", login.json()["access_token"])
            await page.get_by_text("Active workspace", exact=True).wait_for()
            await page.screenshot(path=out / "directory.png", full_page=True)
            await page.get_by_text("Provision New College", exact=True).click()
            await page.get_by_label("Institution Full Name").fill("Harbour College")
            await page.get_by_label("Short Code").fill("HARBOUR")
            await page.get_by_label("Country (optional)").fill("CA")
            await page.get_by_label("Timezone (IANA)").fill("America/Toronto")
            await page.get_by_label("Academic Year Start Month").select_option("9")
            await page.get_by_label("Configure calendars after creating").check()
            await page.screenshot(path=out / "creation.png", full_page=True)
            await page.get_by_text("Create Tenant (Calendar Later)", exact=True).click()
            await page.get_by_text("without a calendar", exact=False).wait_for()
            await page.get_by_text("Active workspace", exact=True).wait_for()
            await page.get_by_text("Save Draft", exact=True).click()
            await page.get_by_text("Draft verified", exact=False).wait_for()
            async with AsyncSessionLocal() as db:
                tenant = await db.scalar(select(Institution).where(Institution.short_name == "HARBOUR"))
                assert tenant and tenant.id != 1
                assert (tenant.country, tenant.timezone, tenant.academic_year_start_month) == ("CA", "America/Toronto", 9)
                draft = await db.scalar(select(SystemSetting.value).where(
                    SystemSetting.institution_id == tenant.id, SystemSetting.key == "institution_onboarding_draft"))
                assert draft["step"] == "calendar"
            await page.reload()
            await page.evaluate("window.start()")
            await page.get_by_text("Active workspace", exact=True).wait_for()
            assert await page.get_by_role("button", name="Harbour College").get_attribute("aria-pressed") == "true"
            await page.get_by_text("Resume Draft", exact=True).click()
            await page.get_by_text("Draft restored", exact=False).wait_for()
            await page.get_by_text("Readiness review", exact=True).click()
            await page.wait_for_selector('nav [aria-current="step"]:nth-child(7)')
            await page.get_by_text("Re-Evaluate Readiness", exact=True).wait_for()
            await page.wait_for_function("document.body.innerText.includes('/ 100')")
            assert await page.locator("nav button").nth(7).get_attribute("aria-disabled") == "true"
            await page.screenshot(path=out / "readiness.png", full_page=True)
            await page.get_by_role("button", name="Review rooms", exact=True).click()
            await page.get_by_text("Add Room", exact=True).click()
            await page.get_by_label("Room Code").first.fill("STUDIO-A")
            await page.get_by_text("Save Draft", exact=True).click()
            await page.get_by_text("Draft verified", exact=False).wait_for()
            await page.reload()
            await page.evaluate("window.start()")
            await page.get_by_text("Resume Draft", exact=True).click()
            await page.get_by_text("Draft restored", exact=False).wait_for()
            assert await page.get_by_label("Room Code").first.input_value() == "STUDIO-A"
            await page.screenshot(path=out / "rooms.png", full_page=True)
            await page.goto(origin + "/")
            async with page.expect_response("**/dashboard/inventory") as pending:
                await page.evaluate("window.start()")
            inventory = await pending.value
            assert inventory.ok and (await inventory.json())["total_rooms"] == 0
            await page.get_by_text("No timetable versions yet", exact=True).wait_for()
            await page.get_by_text("Set up sections", exact=True).wait_for()
            await page.screenshot(path=out / "dashboard.png", full_page=True)
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = tenant.id
                year = AcademicYear(institution_id=tenant.id, year=2031, semester=1, is_current=True)
                db.add(year)
                await db.flush()
                snapshot = build_period_config_snapshot(
                    institution_id=tenant.id, academic_year_id=year.id, shift_code="DAY",
                    calendar_status="APPROVED", blocked_intervals=[], teaching_slots=[{
                        "id": 1, "shift_id": "DAY", "day": "MON", "period": 1,
                        "slot_name": "First", "start_time": "09:00:00", "end_time": "09:50:00",
                        "duration_minutes": 50, "is_blocked": False,
                    }])
                legacy = TimetableVersion(institution_id=tenant.id, academic_year_id=year.id,
                                          version_label="Legacy")
                current = TimetableVersion(institution_id=tenant.id, academic_year_id=year.id,
                    version_label="Current", period_config_snapshot=snapshot, is_current=True)
                db.add_all([legacy, current])
                await db.commit()
            await page.reload()
            await page.evaluate("window.start()")
            await page.locator("#dashboard-version").wait_for()
            await page.get_by_text("No timetable entries to validate", exact=False).wait_for()
            await page.screenshot(path=out / "version.png", full_page=True)
            await page.locator("#dashboard-version").select_option(str(legacy.id))
            await page.get_by_text("historical version has no calendar snapshot", exact=False).first.wait_for()
            await page.screenshot(path=out / "legacy.png", full_page=True)
            assert not failures, failures
        except Exception:
            print("Desktop diagnostics", failures, (await page.locator('[role="alert"]').all_text_contents())[:3])
            await page.screenshot(path=out / "failure.png", full_page=True)
            raise
        finally:
            await browser.close()
