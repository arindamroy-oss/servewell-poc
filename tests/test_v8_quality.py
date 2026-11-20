"""Dispatch 12f classes K, L, M, N and S. Synthetic strings, no ticket-id rules."""
from servewell.guardrails import check_resolution, it_approval_required
from servewell.intake import accept_text
from servewell.kb import chunk_document, load_chunks
from servewell.paper_sequence import head_cleaning
from servewell.power_sequence import repair_power
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Resolution, Step, Triage


def guided(steps, description, chunks):
    ticket = accept_text(description)
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l1_guided", confidence=.95, rationale="synthetic")
    return check_resolution(Resolution(steps=steps), route="l1_guided", ticket=ticket, asset=None, sla={}, context=chunks, policy=PrinterPolicy(load_chunks()), triage=triage)


def test_k_cross_sentence_head_cleaning_is_agent_only_and_roller_stays():
    assert head_cleaning("Inspect the printhead for debris or buildup. If visibly dirty, clean it gently using a lint-free cloth dampened with 70% isopropyl alcohol.")
    assert not head_cleaning("Inspect the print head and rubber feed roller. If residue is present on the roller, clean it with a lint-free cloth dampened with 70% isopropyl alcohol.")
    chunks = chunk_document("runbooks/printer-paper-jam.md", "# Printer\n## Clean\nInspect the printhead for debris or buildup. If visibly dirty, clean it gently using a lint-free cloth dampened with 70% isopropyl alcohol.\nRun a test receipt print.\n")
    source = chunks[-1]
    guard = guided([
        Step(text="Inspect the printhead for debris or buildup. If visibly dirty, clean it gently using a lint-free cloth dampened with 70% isopropyl alcohol.", citations=[source.chunk_id]),
        Step(text="Run a test receipt print.", citations=[source.chunk_id]),
    ], "Receipts are blank.", chunks)
    assert "clean it gently" not in guard.requester_text
    assert "kb_conflict_ipa_concentration" in guard.flags
    assert "test receipt" in guard.requester_text.lower()


def test_l_factory_reset_gates_starmc_navigation_in_the_same_chunk():
    text = "\n".join([
        "# Printer",
        "## Settings",
        "Open StarMC Print v2 -> Settings -> Printer Configuration.",
        "If margins or width are non-standard, reset to defaults and click Restore Factory Settings, then click Save and Apply.",
        "Close the StarMC Print v2 application, reopen it, and run a test receipt print.",
        "Verify the printer is powered on.",
    ])
    chunks = chunk_document("runbooks/printer-wrong-output.md", text)
    source = next(c for c in chunks if "Restore Factory Settings" in c.body)
    steps = [Step(text=line, citations=[source.chunk_id]) for line in [
        "Open StarMC Print v2 -> Settings -> Printer Configuration.",
        "If margins or width are non-standard, reset to defaults and click Restore Factory Settings, then click Save and Apply.",
        "Close the StarMC Print v2 application, reopen it, and run a test receipt print.",
        "Verify the printer is powered on.",
    ]]
    guard = guided(steps, "Receipt text is compressed.", chunks)
    assert "Open StarMC" not in guard.requester_text
    assert "Restore Factory Settings" not in guard.requester_text
    assert "reopen it" not in guard.requester_text
    assert "Open StarMC" in guard.work_note
    assert "powered on" in guard.requester_text.lower()


def test_m_self_restoring_power_step_is_not_split_and_power_on_is_not_repeated():
    policy = PrinterPolicy(load_chunks())
    step = "Power off the printer for 10 seconds, then power it back on to reset the connection."
    out, _, bad = repair_power("Power off the printer and unplug from wall outlet", [Step(text=step)], [], policy)
    assert not bad and any(s.text == step for s in out)
    assert not any(s.text != step and "then" == s.text.strip() for s in out)
    verify = "Verify the printer is powered on and the USB cable is firmly connected."
    out, _, bad = repair_power("Power off the printer (hold POWER button 3 seconds)", [Step(text=verify), Step(text="Check Device Manager.")], [], policy)
    assert not bad
    assert sum(1 for s in out if s.text == "Power on the printer" or s.text.lower().startswith("power on")) <= 1


def test_n_print_queue_clear_and_pos_restart_is_not_it_only():
    text = "Check the StarMC Print v2 print queue on the POS terminal. If jobs are stuck, clear the print queue by right-clicking the printer in system settings and selecting 'Clear Print Queue', then restart the POS system."
    assert not it_approval_required(text)
    assert it_approval_required("In StarMC Print v2, change the character encoding to JIS.")


def test_s_empty_before_you_start_is_omitted():
    policy = PrinterPolicy(load_chunks())
    assert policy.before(set(), []) == ""
    chunks = chunk_document("faq/printers-faq.md", "# FAQ\n## Check\nVerify the printer is powered on and check that the paper roll is loaded correctly.\n")
    source = chunks[-1]
    guard = guided([Step(text="Verify the printer is powered on and check that the paper roll is loaded correctly.", citations=[source.chunk_id])], "The receipt printer is not printing orders.", chunks)
    assert "Before you start" not in guard.requester_text
    assert guard.requester_text.strip()
