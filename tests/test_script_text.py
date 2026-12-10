"""Pasted scripts and the YouTube description builder."""
import pytest

from app.llm import ScriptError, Story, parse_manual_script, write_description


def test_blocks_are_split_on_separator():
    story = parse_manual_script("Babak Satu\nNarasi satu.\n---\nBabak Dua\nNarasi dua.")
    assert len(story.scenes) == 2
    assert story.scenes[0]["narration"] == "Narasi satu."
    assert story.title == "Babak Satu"


def test_blank_lines_split_when_no_separator():
    story = parse_manual_script("Judul\nNarasi satu.\n\nNarasi dua.")
    assert len(story.scenes) == 2


def test_heading_is_prefixed_with_chapter_number():
    story = parse_manual_script("Awal\nNarasi.\n---\nAkhir\nNarasi.")
    assert [s["heading"] for s in story.scenes] == ["Chapter 1 · Awal", "Chapter 2 · Akhir"]


def test_multi_line_narration_is_joined():
    story = parse_manual_script("Bab\nbaris satu\nbaris dua\n---\nBab 2\nlain.")
    assert story.scenes[0]["narration"] == "baris satu baris dua"


def test_numbered_heading_prefix_is_not_repeated():
    story = parse_manual_script("Babak 1 · Hujan\nNarasi.\n---\nBabak 2 · Kertas\nNarasi dua.")
    assert [s["heading"] for s in story.scenes] == [
        "Chapter 1 · Hujan",
        "Chapter 2 · Kertas",
    ]
    assert story.title == "Hujan"


def test_logline_is_clipped_on_a_word_boundary():
    body = ("kata " * 60).strip()
    story = parse_manual_script(f"Judul\n{body}\n---\nLain\nNarasi.")
    logline = story.logline
    assert logline.endswith("…")
    assert (logline[:-1] + " ") in body


def test_empty_script_raises():
    with pytest.raises(ScriptError):
        parse_manual_script("   \n\n  ")


def _story(hashtags=()):
    return Story(
        title="Judul Uji",
        logline="Sebuah logline.",
        visual_style="cinematic",
        characters="",
        scenes=[{"heading": "Chapter 1 · Awal", "narration": "a", "image_prompt": ""},
                {"heading": "Chapter 2 · Akhir", "narration": "b", "image_prompt": ""}],
        hashtags=list(hashtags),
    )


def test_description_has_timestamps_and_disclaimer():
    text = write_description(_story(), [{"start": 0.0}, {"start": 3725.0}], language="id")
    assert "00:00 - Chapter 1 · Awal" in text
    assert "1:02:05 - Chapter 2 · Akhir" in text
    assert "fiksi orisinal" in text
    assert "#StoryRecap #FamilyDrama" in text


def test_description_uses_story_hashtags():
    text = write_description(_story(["#A", "#B"]), [{"start": 0}, {"start": 1}], language="id")
    assert text.rstrip().endswith("#A #B")


def test_description_english_disclaimer():
    text = write_description(_story(), [{"start": 0}, {"start": 1}], language="en")
    assert "original work of fiction" in text
