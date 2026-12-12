"""All UI translation keys, placeholders and selector identifiers must agree."""
import json
from pathlib import Path
from string import Formatter

import pytest


ROOT = Path(__file__).parents[1] / "custom_components/nubert_ble"


def strings(tree, prefix=()):
    result = {}
    for key, value in tree.items():
        if isinstance(value, dict):
            result.update(strings(value, (*prefix, key)))
        else:
            result[(*prefix, key)] = value
    return result


@pytest.mark.parametrize("language", ["en", "de"])
def test_translation_completeness_and_placeholders(language):
    reference = strings(json.loads((ROOT / "strings.json").read_text(encoding="utf-8")))
    translated = strings(json.loads((ROOT / f"translations/{language}.json").read_text(encoding="utf-8")))
    assert reference.keys() == translated.keys()
    formatter = Formatter()
    for key, value in reference.items():
        assert translated[key].strip()
        placeholders = {field for _, field, _, _ in formatter.parse(value) if field}
        assert placeholders == {field for _, field, _, _ in formatter.parse(translated[key]) if field}
    assert {key[-1] for key in translated if key[:3] == ("selector", "model", "options")} == {"auto", "x2", "xs_7500"}
    assert translated[("entity", "select", "preset", "state", "custom")] == ("Individuell" if language == "de" else "Custom")
    for key, options in {
        "channel": {"stereo", "mono"}, "display_content": {"volume", "logo"},
        "display_light": {"normal", "auto_dim", "auto_off"},
    }.items():
        assert {path[-1] for path in translated if path[:4] == ("entity", "select", key, "state")} == options


@pytest.mark.parametrize("language", ["en", "de"])
def test_native_alphabetical_control_order(language):
    entity = json.loads((ROOT / f"translations/{language}.json").read_text(encoding="utf-8"))["entity"]
    number, switch, select = entity["number"], entity["switch"], entity["select"]
    names = [select["preset"]["name"], number["bass"]["name"], number["mid_high"]["name"],
             switch["loudness"]["name"], select["wide_sound"]["name"]]
    names += [number["eq_frequency"]["name"].format(index=i+1, band=band)
              for i, band in enumerate(("60 Hz", "240 Hz", "1 kHz", "3.5 kHz", "16 kHz"))]
    names += [number[key]["name"] for key in ("highpass", "sub_crossover")]
    assert names == sorted(names, key=str.casefold)
    assert select["preset"]["name"] == ("Klangprofil" if language == "de" else "Preset")
