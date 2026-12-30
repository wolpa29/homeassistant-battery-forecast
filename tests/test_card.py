"""Offline dashboard tests with the original JS and synthetic HA states."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
CARD = (
    Path(__file__).resolve().parents[1]
    / "custom_components/battery_soc_forecast/www/card.js"
)
NOW = datetime(2026, 6, 1, 10, tzinfo=UTC)
TAG = "battery-soc-forecast-card"
NEW = "sensor.battery_forecast"
OLD = "sensor.battery_soc_forecast"


def stamp(seconds):
    return (NOW + timedelta(seconds=seconds)).isoformat()


def battery(entity=NEW, **attrs):
    return {
        "entity_id": entity,
        "state": "11",
        "attributes": {
            "unit_of_measurement": "%",
            "forecast": [
                [stamp(0), 11],
                [stamp(90), 10],
                [stamp(900), 10],
                [stamp(86400), 56],
            ],
            "min_soc_limit": 10,
            "max_soc_limit": 90,
            "mode_key": "advanced",
            "generated_at": stamp(0),
            "empty_at_iso": stamp(90),
            "full_at_iso": None,
            "status": "ok",
            "load_method": "profile",
            "household_w": 740,
            **attrs,
        },
    }


@pytest.fixture
def page():
    with playwright.sync_playwright() as pw:
        exe = os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or pw.chromium.executable_path
        if not Path(exe).is_file():
            pytest.skip("install Chromium with playwright install chromium")
        browser = pw.chromium.launch(executable_path=exe, headless=True)
        try:
            with browser.new_context(
                offline=True, viewport={"width": 320, "height": 800}
            ) as ctx:
                page = ctx.new_page()
                try:
                    page.set_default_timeout(2500)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.clock.install(time=NOW)
                    page.set_content(
                        f'<!doctype html><html lang="de"><body><{TAG}></{TAG}></body></html>'
                    )
                    page.add_script_tag(path=str(CARD))
                    page.evaluate("""() => {
                        window.card = document.querySelector("battery-soc-forecast-card");
                        window.root = card.shadowRoot;
                        window.show = (state, lang="de") => {
                            card.setConfig({entity:state.entity_id});
                            card.hass = {states:{[state.entity_id]:state}, locale:{language:lang},
                                config:{time_zone:"UTC"}};
                        };
                    }""")
                    yield page
                    assert errors == []
                finally:
                    page.close()
        finally:
            browser.close()


def test_editor_and_yaml(page):
    """Power data must never be shown as percentages, even with manual YAML."""
    pv = battery("sensor.pv", unit_of_measurement="W")
    pv["state"] = "4000"
    invalid = battery("sensor.wrong", forecast=[[stamp(0), 50], [stamp(900), 101]])
    plain = battery("sensor.plain", forecast=None)
    duplicate = battery("sensor.duplicate", forecast=[[stamp(0), 0], [stamp(0), 1]])
    for wrong in [pv, invalid, plain, duplicate]:
        page.evaluate("state => show(state)", wrong)
        assert page.locator(".value").count() == 0
        assert "Battery Forecast" in page.locator(".empty").inner_text()
    other = battery("sensor.garage", friendly_name="<b>Garage</b>")
    states = {
        s["entity_id"]: s for s in [pv, invalid, plain, duplicate, battery(OLD), other]
    }
    page.evaluate(
        """states => {
        window.hass={states,locale:{language:"de"}};
        window.editor=card.constructor.getConfigElement();
        document.body.append(editor);
        editor.addEventListener("config-changed",e=>window.saved=e.detail.config);
        editor.setConfig({type:"custom:battery-soc-forecast-card",entity:"sensor.pv"});
        editor.hass=hass;
    }""",
        states,
    )
    assert page.evaluate("card.constructor.getStubConfig(hass).entity") == OLD
    assert page.evaluate("window.customCards[0].name") == "Battery Forecast"
    assert page.locator("select").input_value() == ""
    assert page.locator("option").evaluate_all("opts=>opts.map(o=>o.value)") == [
        "",
        OLD,
        "sensor.garage",
    ]
    assert page.locator("option b").count() == 0
    page.locator("select").select_option("sensor.garage")
    page.locator("input").fill("Garage")
    page.locator("input").press("Tab")
    assert page.evaluate("saved") == {
        "type": f"custom:{TAG}",
        "entity": "sensor.garage",
        "name": "Garage",
    }
    assert (
        page.evaluate(
            "state => card.constructor.getStubConfig({states:{...hass.states,[state.entity_id]:state}}).entity",
            battery(),
        )
        == NEW
    )
    page.evaluate("state => show(state)", battery(OLD))
    assert page.locator(".value").inner_text().replace("\n", "") == "11%"


def test_limits_and_source_status(page):
    """Separate source health from actual temporal coverage and use real clock times."""
    page.evaluate(
        "state => show(state)",
        battery(
            status="partial",
            reason="pv_cached",
            coverage_shortened=False,
            power_issue="conflicting_power",
        ),
    )
    assert "PV gespeichert" in page.locator(".sub").inner_text()
    assert "Verkürzt" not in page.locator(".sub").inner_text()
    assert "10:00" in page.locator(".sub").inner_text()
    assert "gleichzeitig" in page.locator(".issue").inner_text()
    assert "Hauslast · Profil" in page.locator(".summary").inner_text()
    assert "740 W" in page.locator(".summary").inner_text()
    assert page.locator(".plot line").count() == 2
    assert "Ladegrenze 90 %" in page.locator(".key").inner_text()
    assert page.locator(".stat strong").all_text_contents() == ["—", "10:01", "56 %"]
    page.locator(".plot").press("ArrowRight")
    assert "10:01 · 10 %" in page.locator(".tip").inner_text()
    page.locator(".switcher button").first.click()
    assert (
        page.locator(".switcher button").first.get_attribute("aria-pressed") == "true"
    )
    page.clock.fast_forward(300000)
    page.evaluate(
        "state => show(state)",
        battery(
            status="partial",
            reason="pv_gap",
            pv_condition="pv_cached",
            coverage_shortened=True,
            load_method="smoothed",
        ),
    )
    assert "Verkürzt" in page.locator(".sub").inner_text()
    assert "PV gespeichert" in page.locator(".sub").inner_text()
    assert "Geglättet" in page.locator(".summary").inner_text()
    assert "Jetzt" not in page.locator("ha-card").inner_text()
    assert page.locator(".stat strong").nth(1).inner_text() == "10:01"
    page.evaluate(
        "state => show(state,'en')",
        battery(
            empty_at_iso=stamp(-600),
            load_method="instant",
            power_issue="power_unavailable",
        ),
    )
    assert "Battery power unavailable" in page.locator(".issue").inner_text()
    assert "Home load · Live" in page.locator(".summary").inner_text()
    assert page.locator(".stat strong").nth(1).inner_text() == "09:50"


def test_ending_between_updates(page):
    """No HA state change is required to notice a linear projection ending."""
    page.evaluate(
        "state => show(state)",
        battery(
            mode_key="linear",
            forecast=[[stamp(0), 11], [stamp(40), 10]],
            empty_at_iso=stamp(40),
        ),
    )
    assert page.locator(".stat strong").nth(1).inner_text() == "10:00:40"
    page.evaluate(
        "state => show(state)",
        battery(mode_key="linear", forecast=[[stamp(0), 11], [stamp(90), 10]]),
    )
    assert "Linear" in page.locator(".sub").inner_text()
    assert "Hauslast" not in page.locator(".summary").inner_text()
    page.clock.fast_forward(120000)
    assert "Prognoseende erreicht" in page.locator(".sub").inner_text()
    assert "Neue Messung ausstehend" in page.locator(".summary").inner_text()
    assert "Nicht verfügbar" not in page.locator("ha-card").inner_text()
    assert page.locator(".value").is_visible()
    assert page.locator(".stat strong").nth(1).inner_text() == "10:01"
    page.evaluate("state => show(state)", battery() | {"state": "unavailable"})
    assert page.locator(".value").count() == 0


def test_compact_dark_card(page):
    """Preserve readable limits and source warnings on small dashboards."""
    state = battery(
        power_issue="invalid_power",
        status="partial",
        reason="pv_gap",
        coverage_shortened=True,
    )
    state["state"] = "100"
    page.evaluate(
        """state => {
        document.body.style.fontFamily = "Arial,sans-serif";
        show(state);
        card.hass={...card._hass,themes:{darkMode:true}};
    }""",
        state,
    )
    assert page.locator("ha-card.dark").count() == 1
    for width in [245, 305, 320, 380, 460]:
        page.set_viewport_size({"width": width, "height": 800})
        page.evaluate("card.draw()")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        assert page.evaluate(
            """[...root.querySelectorAll(".value,.stat strong,.stat .label,.summary,.issue,.sub,.name")].every(el=>el.scrollWidth <= el.clientWidth+1)"""
        )
