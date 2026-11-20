from servewell.kb import chunk_document, kb_fingerprint, load_chunks


def test_chunk_ids_sources_and_fingerprint():
    chunks = load_chunks()
    assert len({c.doc_id for c in chunks}) == 48
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert chunks == load_chunks()
    assert all(c.start_line <= c.end_line for c in chunks)
    assert len(kb_fingerprint()) == 64


def test_heading_hierarchy_and_kb_change(tmp_path):
    text = "# Test\nIntro\n## Parent\nA\n### Child\nB\n"
    chunks = chunk_document("runbooks/test.md", text)
    assert [c.heading for c in chunks] == ["Overview", "Parent", "Parent / Child"]
    assert chunks[-1].start_line == 5
    root = tmp_path / "kb"
    root.mkdir()
    file = root / "a.md"
    file.write_text(text, encoding="utf-8")
    before = kb_fingerprint(tmp_path)
    file.write_text(text + "Changed", encoding="utf-8")
    assert kb_fingerprint(tmp_path) != before
