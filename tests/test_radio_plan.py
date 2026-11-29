from pathlib import Path

from localvoice.radio_plan import RadioPlan, available_regions


def test_baden_wuerttemberg_organization_keywords():
    plan = RadioPlan.load("baden_wuerttemberg")
    assert plan.detect_organization("Florian Stuttgart 1/46-1") == "Feuerwehr"
    assert plan.detect_organization("Florentine Stuttgart 1/46-1") == "Feuerwehr"
    assert plan.detect_organization("Äskulap Karlsruhe 1/83-1") == "Deutsches Rotes Kreuz"
    assert plan.detect_organization("Christoph 41") == "Rettungshubschrauber"
    assert "Florian" in plan.hotwords()
    assert "Feuerwehr" not in plan.hotwords()
    matches = plan.find_tactical_identifiers("Rotkreuz Stuttgart 1/83-1 Rettungswagen")
    assert any(item.number == "83" and item.scope == "rettungsdienst" for item in matches)


def test_user_radio_plan_overrides_bundled_plan(tmp_path: Path):
    region = tmp_path / "mein_land"
    region.mkdir()
    (region / "organizations.csv").write_text(
        "organization,mode,keywords,usage\nTest,TMO,Alpha,Test\nTest,DMO,Beta,Test\n",
        encoding="utf-8",
    )
    plan = RadioPlan.load("mein_land", tmp_path)
    assert plan.detect_organization("Alpha Ort") == "Test"
    assert plan.detect_organization("Beta Ort") == "Test"
    assert "mein_land" in available_regions(tmp_path)
