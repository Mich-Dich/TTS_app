from voxdesk.text.chunker import build_chunks, pack, split_sentences
from voxdesk.text.parse import ParseOptions, clean_inline, detect_format, parse_markdown, parse_plain

BASE = {"voice": "af_heart", "speed": 1.0, "tone": "neutral", "max_chars": 120,
        "paragraph_pause_ms": 400, "heading_pause_ms": 800}

MD = """---
title: Test
---
# Book title

Intro paragraph with **bold**, *italic*, `code` and a [link](http://x.y/z).

<!-- tts: tone=calm voice=bf_emma -->
## Chapter 1

First chapter. Mr. Smith arrived at 5 p.m. sharp! Did he?

- item one
- item two

```python
print("never read")
```

| a | b |
|---|---|
| 1 | 2 |

## Chapter 2

Back to defaults here.

[[tts: tone=excited]]

Excited part now.

<!-- tts: pause=2s -->

---

### Sub

<!-- tts: skip -->
## Appendix

Should be skipped.
"""


def test_clean_inline():
    assert clean_inline("**a** _b_ [c](http://d) ![e](f.png) `g`") == "a b c e g"


def test_detect():
    assert detect_format(MD) == "markdown"
    assert detect_format("Just a plain letter.\n\nRegards") == "plain"
    assert detect_format("x", "notes.MD") == "markdown"


def test_markdown_sections_and_directives():
    secs = parse_markdown(MD)
    titles = [s.title for s in secs]
    assert titles[0] == "Book title"
    assert "Chapter 1" in titles and "Chapter 2" in titles and "Appendix" in titles
    ch1 = secs[titles.index("Chapter 1")]
    assert ch1.directives["tone"] == "calm" and ch1.directives["voice"] == "bf_emma"
    text1 = " ".join(b.text for b in ch1.blocks)
    assert "never read" not in text1 and "item one." in text1
    ch2 = secs[titles.index("Chapter 2")]
    assert "tone" not in ch2.directives            # chapter-1 scope closed
    cont = secs[titles.index("Chapter 2") + 1]
    assert cont.cont and cont.directives["tone"] == "excited"
    app = secs[titles.index("Appendix")]
    assert app.directives.get("skip") is True
    intro = secs[0].blocks[1].text
    assert intro == "Intro paragraph with bold, italic, code and a link."


def test_chunks_skip_and_pause():
    chunks = build_chunks(parse_markdown(MD), BASE)
    joined = " ".join(c.text for c in chunks)
    assert "Should be skipped" not in joined
    calm = [c for c in chunks if c.tone == "calm"]
    assert calm and all(c.voice == "bf_emma" and c.speed < 1.0 for c in calm)
    excited = [c for c in chunks if c.tone == "excited"]
    assert excited[0].text == "Excited part now."
    assert excited[0].pause_after_ms >= 2000 + 1200   # pause directive + hr
    assert excited[-1].text == "Sub."                  # sub-heading inherits the tone
    assert all(len(c.text) <= 120 for c in chunks)


def test_overrides_win():
    secs = parse_markdown(MD)
    i = [s.title for s in secs].index("Chapter 1")
    chunks = build_chunks(secs, BASE, {str(i): {"voice": "am_adam", "speed": 1.3}})
    c = [c for c in chunks if c.section == i]
    assert all(x.voice == "am_adam" and x.speed == 1.3 for x in c)


def test_sentences():
    s = split_sentences("Dr. Who met J. R. Tolkien. It was 3.14 o'clock… really? Yes! e.g. this stays.")
    assert s[0] == "Dr. Who met J. R. Tolkien."
    assert s[-1] == "Yes! e.g. this stays."


def test_pack_long_sentence():
    long = "word " * 200
    out = pack(long, 100)
    assert all(len(p) <= 100 for p in out) and sum(len(p.split()) for p in out) == 200


def test_plain_chapters_and_wrapping():
    txt = "CHAPTER ONE\n\nIt was a dark\nand stormy night.\n\n[[tts: tone=dramatic]]\n\nThunder.\n\nChapter 2\n\nMorning."
    secs = parse_plain(txt, ParseOptions())
    assert [s.title for s in secs][:1] == ["CHAPTER ONE"]
    assert secs[0].blocks[1].text == "It was a dark and stormy night."
    assert any(s.directives.get("tone") == "dramatic" for s in secs)
    last = secs[-1]
    assert last.title == "Chapter 2" and "tone" not in last.directives


def test_large_text_is_fast():
    import time
    para = "This is a sentence of moderate length, with a clause. " * 8
    doc = "\n\n".join(f"## Part {i}\n\n{para}\n\n{para}" for i in range(2000))  # ~2 MB
    t = time.time()
    chunks = build_chunks(parse_markdown(doc), dict(BASE, max_chars=320))
    assert len(chunks) > 8000
    assert time.time() - t < 10


def test_code_is_speakable():
    from voxdesk.text.code import speakable_code
    assert speakable_code("Use std::option<test> here.") == "Use std option of test here."
    assert speakable_code("a HashMap<String, Vec<u8>> map") == "a HashMap of String, Vec of u8 map"
    assert speakable_code("call ::global and Foo::~Foo()") == "call global and Foo ~Foo"
    assert speakable_code("node->next is null") == "node next is null"
    # prose stays untouched
    for s in ("Meet at 10:30. Note: a < b and c > d.", "if a<b and c>d then", "x -> y"):
        assert speakable_code(s) == s


def test_code_in_markdown_and_plain_chunks():
    md = "Return a `std::option<test>` or std::vector<int> from <b>here</b>."
    joined = " ".join(c.text for c in build_chunks(parse_markdown(md), BASE))
    assert joined == "Return a std option of test or std vector of int from here."
    plain = " ".join(c.text for c in build_chunks(parse_plain("Use std::option<test> now."), BASE))
    assert plain == "Use std option of test now."
    assert "::" not in joined and ":" not in plain
