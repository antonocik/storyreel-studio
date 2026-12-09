"""Subtitle cue grouping and the SRT/ASS writers."""
from pathlib import Path

from app.subtitles import build_ass, build_cues, build_srt


def words(*pairs):
    return [{"text": text, "start": start, "end": end} for text, start, end in pairs]


def test_cue_breaks_on_sentence_end():
    cues = build_cues(words(("Halo", 0.0, 0.4), ("dunia.", 0.4, 0.9), ("Kedua", 0.9, 1.4),
                            ("kalimat.", 1.4, 2.0)))
    assert [c["text"] for c in cues] == ["Halo dunia.", "Kedua kalimat."]


def test_cue_respects_max_chars():
    long_words = words(*[(f"kata{i}", i * 0.3, i * 0.3 + 0.25) for i in range(30)])
    cues = build_cues(long_words, max_chars=32)
    assert len(cues) > 1
    assert all(len(cue["text"]) <= 32 for cue in cues)


def test_cue_respects_max_duration():
    slow = words(*[(f"w{i}", i * 1.5, i * 1.5 + 1.4) for i in range(10)])
    cues = build_cues(slow, max_dur=4.8)
    assert all(cue["end"] - cue["start"] <= 4.8 + 1.2 for cue in cues)


def test_cues_never_overlap():
    cues = build_cues(words(*[(f"w{i}", i * 0.2, i * 0.2 + 0.18) for i in range(40)]))
    for first, second in zip(cues, cues[1:]):
        assert first["end"] <= second["start"]


def test_srt_writes_indexed_blocks(tmp_path: Path):
    cues = [{"start": 0.0, "end": 1.5, "text": "Halo dunia"},
            {"start": 1.5, "end": 3.0, "text": "Baris kedua"}]
    out = build_srt(tmp_path / "subs.srt", cues)
    body = out.read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:01,500\nHalo dunia" in body
    assert "2\n00:00:01,500 --> 00:00:03,000\nBaris kedua" in body


def test_ass_contains_title_chapter_and_narration(tmp_path: Path):
    out = build_ass(
        tmp_path / "subs.ass",
        cues=[{"start": 6.0, "end": 8.0, "text": "Narasi pertama"}],
        chapters=[{"start": 5.0, "text": "Chapter 1 · Awal"}],
        title_card={"start": 0.3, "end": 4.8, "title": "Judul", "subtitle": "Logline"},
        width=1920, height=1080, kicker="CERITA ORISINAL",
    )
    body = out.read_text(encoding="utf-8")
    assert "PlayResX: 1920" in body
    assert "Judul" in body and "CERITA ORISINAL" in body
    assert "Chapter 1 · Awal" in body
    assert "Narasi pertama" in body


def test_ass_portrait_uses_narrow_margins(tmp_path: Path):
    out = build_ass(tmp_path / "p.ass", cues=[], chapters=[], title_card=None,
                    width=1080, height=1920)
    body = out.read_text(encoding="utf-8")
    narration = next(line for line in body.splitlines() if line.startswith("Style: Narration"))
    fields = narration.split(",")
    assert fields[-4:-1] == [str(int(1080 * 0.06))] * 2 + [str(int(1920 * 0.15))]


def test_cue_keeps_the_words_it_was_built_from():
    cue = build_cues(words(("Halo", 0.0, 0.4), ("dunia.", 0.4, 0.9)))[0]
    assert [w["text"] for w in cue["words"]] == ["Halo", "dunia."]


def test_karaoke_writes_one_line_per_word(tmp_path: Path):
    cues = build_cues(words(("Halo", 0.0, 0.4), ("dunia.", 0.4, 0.9)))
    out = build_ass(tmp_path / "k.ass", cues=cues, chapters=[], title_card=None,
                    width=1920, height=1080, highlight=True)
    events = [ln for ln in out.read_text(encoding="utf-8").splitlines()
              if ln.startswith("Dialogue:") and "Narration" in ln]
    assert len(events) == 2
    assert "{\\c&H78BEE6&}Halo{\\c&HFFFFFF&} dunia." in events[0]
    assert "Halo {\\c&H78BEE6&}dunia.{\\c&HFFFFFF&}" in events[1]


def test_karaoke_is_off_by_default(tmp_path: Path):
    cues = build_cues(words(("Halo", 0.0, 0.4), ("dunia.", 0.4, 0.9)))
    out = build_ass(tmp_path / "n.ass", cues=cues, chapters=[], title_card=None,
                    width=1920, height=1080)
    body = out.read_text(encoding="utf-8")
    assert "78BEE6" not in body
    assert body.count("Style: Narration") == 1
