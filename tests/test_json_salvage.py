"""The model's JSON is unreliable; these are the shapes we have actually seen."""
import json

import pytest

from app.llm import ScriptError, _close_json, _extract_json


def test_plain_json():
    assert _extract_json('{"chapters": [{"heading": "A"}]}') == {"chapters": [{"heading": "A"}]}


def test_code_fence_is_stripped():
    assert _extract_json('```json\n{"title": "T"}\n```') == {"title": "T"}


def test_prose_before_json_uses_the_real_object():
    text = 'Sure! Here is the JSON {not json} then:\n{"chapters": [{"heading": "B"}]}'
    assert _extract_json(text) == {"chapters": [{"heading": "B"}]}


def test_raw_newline_inside_string():
    text = '{"summary": "line one\nline two"}'
    assert _extract_json(text)["summary"] == "line one\nline two"


def test_trailing_comma():
    assert _extract_json('{"chapters": [{"heading": "F"},]}')["chapters"] == [{"heading": "F"}]


def test_answer_cut_mid_string_keeps_complete_chapters():
    text = ('{"chapters": [{"heading": "A", "summary": "done"},'
            ' {"heading": "B", "summary": "cut mid')
    chapters = _extract_json(text)["chapters"]
    assert [c["heading"] for c in chapters] == ["A"]


def test_answer_cut_mid_object_still_closes_brackets():
    text = '{"chapters": [{"heading": "D", "summary": "x"}, {"heading": "E"'
    assert _extract_json(text)["chapters"][1]["heading"] == "E"


def test_one_bracket_too_many():
    text = '{"chapters": [{"heading": "G"}, {"heading": "H"}}]}'
    assert [c["heading"] for c in _extract_json(text)["chapters"]] == ["G", "H"]


def test_array_closed_after_the_object():
    text = '{"chapters": [{"heading": "I"}, {"heading": "J"} }'
    assert [c["heading"] for c in _extract_json(text)["chapters"]] == ["I", "J"]


def test_no_json_at_all_raises():
    with pytest.raises(ScriptError):
        _extract_json("I am sorry, I cannot help with that.")


def test_close_json_cuts_back_to_last_complete_object():
    raw = '{"chapters": [{"heading": "A"}, {"heading": "B", "summary": "half'
    assert json.loads(_close_json(raw)) == {"chapters": [{"heading": "A"}]}
