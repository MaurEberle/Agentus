from app.run.orchestrate import (
    agent_think_text,
    control_source,
    match_agent,
    orchestrator_instructions,
    parse_orchestrator_action,
    reject_reason,
    salvage_tool_calls,
)


def test_parse_actions() -> None:
    assert parse_orchestrator_action('{"action":"ask","text":"Welche Sprache?"}') == {
        "action": "ask",
        "text": "Welche Sprache?",
        "agent": "",
        "task": "",
        "source": "",
    }
    assert parse_orchestrator_action('{"action":"think","text":"Senior als Nächstes."}') == {
        "action": "think",
        "text": "Senior als Nächstes.",
        "agent": "",
        "task": "",
        "source": "",
    }
    assert reject_reason('{"action":"think","text":""}') is None
    fenced = '```json\n{"action":"call","agent":"ag","task":"schreib"}\n```'
    parsed = parse_orchestrator_action(fenced)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "ag"
    assert parsed["task"] == "schreib"
    assert parsed["source"] == ""


def test_control_source_falls_back_to_reasoning() -> None:
    json_call = '{"action":"call","agent":"ag","task":"schreib"}'
    assert control_source("", json_call) == json_call
    assert control_source("Hallo", json_call) == "Hallo"
    assert control_source("<think>nur nachdenken</think>", json_call) == json_call


def test_plain_text_is_a_reply() -> None:
    assert parse_orchestrator_action("Hallo")["action"] == "reply"
    assert parse_orchestrator_action("Hallo")["text"] == "Hallo"
    assert reject_reason("Hallo") is None


def test_json_reply_is_kept() -> None:
    raw = '{"action":"reply","text":"Ich lasse den Autor schreiben."}'
    assert parse_orchestrator_action(raw)["action"] == "reply"
    assert reject_reason(raw) is None


def test_truncated_call_json_still_calls() -> None:
    # The task string is closed; the object is cut off after the next quote, as in the Storymaker run.
    raw = '{"action":"call","agent":"Autor","task":"Schreibe eine freundliche Kindergeschichte.","'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Autor"
    assert parsed["task"] == "Schreibe eine freundliche Kindergeschichte."


def test_prose_call_is_a_call() -> None:
    raw = 'Call agent-7fef4344 with the full German story under the title "Der Tiger auf dem Bauernhof".'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "agent-7fef4344"
    assert "Tiger auf dem Bauernhof" in parsed["task"]
    assert reject_reason(raw) is None


def test_prose_call_with_comma_is_a_call() -> None:
    raw = "Call Senior, implement the expression engine."
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Senior"
    assert parsed["task"] == "implement the expression engine."
    assert reject_reason(raw) is None


def test_think_only_prose_stays_empty() -> None:
    assert reject_reason("<think>I should call Senior next.</think>") == "empty"


def test_think_only_json_is_a_call() -> None:
    raw = '<think>{"action":"call","agent":"ag","task":"schreib"}</think>'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "ag"
    assert parsed["task"] == "schreib"
    assert reject_reason(raw) is None


def test_visible_reply_beats_hidden_call() -> None:
    raw = 'Scaffold steht.<think>{"action":"call","agent":"ag","task":"schreib"}</think>'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "reply"
    assert "Scaffold steht." in parsed["text"]
    assert reject_reason(raw) is None


def test_empty_ask_is_rejected() -> None:
    raw = '{"action":"ask","text":""}'
    assert reject_reason(raw) == "empty"


def test_reply_keeps_the_only_other_string() -> None:
    raw = '{"action":"reply","message":"Die Datei wurde aufbereitet."}'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "reply"
    assert parsed["text"] == "Die Datei wurde aufbereitet."
    assert reject_reason(raw) is None


def test_ask_keeps_the_question_field() -> None:
    raw = '{"action":"ask","question":"Von welchem Flughafen startest du?"}'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "ask"
    assert parsed["text"] == "Von welchem Flughafen startest du?"
    assert reject_reason(raw) is None


def test_canonical_text_wins_over_another_string() -> None:
    raw = '{"action":"reply","text":"Kurz","message":"Lang"}'
    assert parse_orchestrator_action(raw)["text"] == "Kurz"
    assert reject_reason(raw) is None


def test_two_unnamed_strings_stay_empty() -> None:
    raw = '{"action":"reply","message":"A","content":"B"}'
    assert parse_orchestrator_action(raw)["text"] == ""
    assert reject_reason(raw) == "empty"


def test_reply_ignores_tool_markup_after_the_object() -> None:
    raw = (
        '{"action":"reply","message":"Die Datei wurde aufbereitet."}'
        "</arg_value><arg_key>action</arg_key><arg_value>finish</arg_value></tool_call>"
    )
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "reply"
    assert parsed["text"] == "Die Datei wurde aufbereitet."
    assert reject_reason(raw) is None


def test_pasted_story_with_broken_quotes_is_not_a_call() -> None:
    story = "Wort " * 80 + 'fragte: "hallo" und weiter'
    raw = '{"action":"call","agent":"Translate","task":"' + story + '"}'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "reply"


def test_instructions_name_each_channel_and_stay_sequential() -> None:
    text = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")])
    assert "one agent at a time" in text
    assert "private channel" in text
    assert "id: ag" in text
    assert "parallel" not in text
    # Run bd3cfb0f: the course of all calls is in the prompt, the latest result per agent in full.
    assert "numbered status line, oldest first" in text
    assert "the start of its task, the files it changed" in text
    assert "the full text stays in memory" in text
    assert "a later call may already have done or fixed" in text
    assert "stored text" in text
    assert "Do not write that you might ask" in text
    assert "without waiting" in text
    assert "Do not announce a call" in text
    assert "Use think for internal planning" in text
    assert '{"action":"think","text":"..."}' in text
    assert '{"action":"call","agent":"<id or name>","task":"..."}' in text
    assert 'Set source to "none"' in text
    assert "exactly one agent has stored text" in text


def test_instructions_have_fixed_sections_in_order() -> None:
    text = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")], ["file_access"])
    order = [text.index(head) for head in ("# Role", "# Agents", "# Your tools", "# Data", "# Today", "# Decision")]
    assert order == sorted(order)
    assert text.startswith("leite\n\n# Role\nYou orchestrate this agent network")
    # Reiseplaner run, 2026-11-30: own tools for checking and finishing, the agents' work stays theirs.
    assert "Work that matches an agent's role goes to that agent" in text
    assert "writing the final document from their results" in text
    assert "You do not implement anything yourself." not in text
    # The decision format comes last, after the tool text.
    assert text.rstrip().endswith("Write ask, reply, think, and finish text in the user's language.")


def test_instructions_say_when_the_orchestrator_has_no_tools() -> None:
    """Coder_Team run, 2026-11-20: nothing said so, and it planned to check the files itself."""
    plain = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")])
    assert "# Your tools\nYou have no tools of your own." in plain
    assert "cannot read, search or change files" in plain
    assert "call an agent that has the tool" in plain
    # No tool names: nothing to invent a call from.
    assert "terminal" not in plain.lower() and "file_access" not in plain
    withheld = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")], [], tools_connected=True)
    assert "# Your tools\nNot available on this turn. Call an agent or ask." in withheld


def test_instructions_carry_the_overview_and_the_agent_tools() -> None:
    overview = "Files: you have no file access.\nOther tools connected to you:\n- Websuche (web_search): searches"
    text = orchestrator_instructions(
        "leite",
        [("ag", "Schreiber", "schreibe")],
        [],
        tools_connected=True,
        overview=overview,
        agent_tools={"ag": "file access (read and change) in C:/p, terminal (npm)"},
    )
    assert "Not available on this turn. Call an agent or ask.\nFiles: you have no file access." in text
    assert "- id: ag\n  name: Schreiber\n  tools: file access (read and change) in C:/p, terminal (npm)\n" in text
    opened = orchestrator_instructions(
        "leite",
        [("ag", "Schreiber", "schreibe")],
        ["file_access"],
        overview="Files: you can read and change files in C:/p yourself.",
    )
    assert "Available now: file_access.\nUse them to check the agents' work" in opened
    assert "Files: you can read and change files in C:/p yourself." in opened


def test_instructions_list_the_open_tools_and_their_rules() -> None:
    text = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")], ["file_access", "terminal"])
    assert "# Your tools\nAvailable now: file_access, terminal." in text
    assert "repairing a failed step" not in text and "reading files only" not in text
    assert "your last three tool results" in text
    assert "up to 50 tools per decision" in text
    assert "Five failed tool calls in a row start a think round" in text
    assert "Two failed think rounds in a row stop the run" in text
    assert "withdrawn for the rest of that decision" in text
    assert 'there is no action "write"' in text


def test_instructions_carry_today_s_date() -> None:
    """Reiseplaner run, 2026-11-30: every search asked for April 2025."""
    from datetime import date

    from app.run.today import today_section

    assert today_section(date(2026, 11, 30)) == (
        "# Today\nToday is Monday, 30 November 2026 (2026-11-30), the local date of this computer. "
        "Use it for anything that depends on the date, such as the next April or how old a source is; "
        "your training data is older."
    )
    text = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")])
    assert "# Today\nToday is " in text and date.today().isoformat() in text


def test_instructions_during_takeover() -> None:
    text = orchestrator_instructions("leite", [("ag", "Schreiber", "schreibe")], ["file_access"], takeover=True)
    assert "# Takeover\nTakeover is active." in text
    assert "Do not call the closed agent." in text


def test_match_agent_by_id_or_name() -> None:
    roster = [("ag", "Schreiber"), ("other", "Prüfer")]
    assert match_agent("ag", roster) == "ag"
    assert match_agent("schreiber", roster) == "ag"
    assert match_agent("nein", roster) is None


def test_agent_think_text() -> None:
    assert agent_think_text('{"action":"think","text":"plan write"}') == "plan write"
    assert agent_think_text('{"action":"think","text":""}') == "…"
    assert agent_think_text("<think>planning the write</think>") == "planning the write"
    assert agent_think_text("", "native reasoning") == "native reasoning"
    assert agent_think_text("Ich habe gespeichert.") is None
    assert agent_think_text("Ich habe gespeichert.", "hidden") is None
    assert agent_think_text("<think>hidden</think>sichtbar") is None
    assert agent_think_text("") is None
    assert agent_think_text("   ") is None
    assert agent_think_text('{"action":"think","text":"plan"}', has_tools=True) is None
    assert (
        agent_think_text(
            '{"action":"think","text":"plan"}</arg_value></tool_call>',
            has_tools=True,
        )
        is None
    )
    assert agent_think_text("<think>hidden</think>", has_tools=True) == "hidden"
    assert agent_think_text("", "native reasoning", has_tools=True) == "native reasoning"


def test_first_json_object_keeps_source() -> None:
    raw = (
        '{"action":"call","agent":"Senior","task":"implement","source":"Architekt"}'
        '{"action":"think","text":"also"}'
    )
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Senior"
    assert parsed["task"] == "implement"
    assert parsed["source"] == "Architekt"


def test_salvage_keeps_closed_source() -> None:
    raw = '{"action":"call","agent":"Autor","task":"Schreibe.","source":"ag","'
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Autor"
    assert parsed["source"] == "ag"


def test_salvage_tool_calls_from_xml() -> None:
    json_block = (
        '<tool_call>\n{"name": "file_access", "arguments": '
        '{"action": "write", "path": "a.txt", "content": "x"}}\n</tool_call>'
    )
    calls = salvage_tool_calls(json_block, ["file_access"])
    assert len(calls) == 1
    assert calls[0].name == "file_access"
    assert "a.txt" in calls[0].arguments
    xml = (
        "<tool_call>write_file\n"
        "<arg_key>path</arg_key>\n<arg_value>src/a.ts</arg_value>\n"
        "</tool_call>"
    )
    mapped = salvage_tool_calls(xml, ["mcp__abc__write_file"])
    assert len(mapped) == 1
    assert mapped[0].name == "mcp__abc__write_file"
    assert "src/a.ts" in mapped[0].arguments
    named = salvage_tool_calls(
        "<function=file_access><parameter=action>write</parameter>"
        "<parameter=path>b.txt</parameter></function>",
        ["file_access"],
    )
    assert len(named) == 1
    assert named[0].name == "file_access"
    assert salvage_tool_calls('{"action":"think","text":"x"}</arg_value></tool_call>') == []


def test_broken_action_markup_is_a_call() -> None:
    raw = (
        "Gut, die Struktur steht.\n"
        "<tool_call> <function=action> call </parameter> "
        "<parameter=agent> Senior </parameter> "
        "<parameter=task> Schreibe src/hooks/useTodos.ts </parameter> "
        "</tool_call>"
    )
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Senior"
    assert parsed["task"] == "Schreibe src/hooks/useTodos.ts"
    assert reject_reason(raw) is None


def test_broken_think_markup_is_a_think() -> None:
    raw = (
        "<tool_call><function=action> think </parameter>"
        "<parameter=text>Als Nächstes Senior.</parameter></tool_call>"
    )
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "think"
    assert parsed["text"] == "Als Nächstes Senior."
    assert reject_reason(raw) is None


def test_markup_call_without_agent_is_unreadable() -> None:
    raw = "<tool_call><function=action> call </parameter></tool_call>"
    assert parse_orchestrator_action(raw)["action"] == "reply"
    assert reject_reason(raw) == "unreadable"


def test_file_tool_markup_stays_a_reply() -> None:
    raw = "<function=file_access><parameter=path>a.txt</parameter></function>"
    assert parse_orchestrator_action(raw)["action"] == "reply"
    assert reject_reason(raw) is None
    read = (
        "<tool_call><function=file_access><parameter=action>read</parameter>"
        "<parameter=path>todo-app/src/lib/types.ts</parameter></function></tool_call>"
    )
    assert parse_orchestrator_action(read)["action"] == "reply"
    assert reject_reason(read) is None
    assert salvage_tool_calls(read, ["file_access"])[0].name == "file_access"


def test_function_call_markup_is_a_call() -> None:
    raw = (
        "<tool_call>\n<function=call>\n"
        "<parameter=agent>\nSenior\n</parameter>\n"
        "<parameter=task>\nSchreibe todo-app/src/components/TodoItem/TodoItem.tsx\n</parameter>\n"
        "</function>\n</tool_call>"
    )
    parsed = parse_orchestrator_action(raw)
    assert parsed["action"] == "call"
    assert parsed["agent"] == "Senior"
    assert "TodoItem.tsx" in parsed["task"]
    assert reject_reason(raw) is None
    assert salvage_tool_calls(raw, ["file_access"]) == []


def test_takeover_instructions_replace_the_agent_rule() -> None:
    text = orchestrator_instructions(
        "leite",
        [("ag", "Schreiber", "schreibe")],
        ["file_access"],
        takeover=True,
    )
    assert "Takeover is active" in text
    assert "Do not call the closed agent" in text
    assert "At most two tool rounds" not in text


def test_match_agent_role_alias() -> None:
    roster = [
        ("agent-senior", "Senior"),
        ("agent-repo", "Repository"),
        ("agent-arch", "Architekt"),
        ("agent-pm", "Prompt-Manager"),
    ]
    assert match_agent("Senior-Coder", roster) == "agent-senior"
    assert match_agent("senior coder", roster) == "agent-senior"
    assert match_agent("Repo-Manager", roster) == "agent-repo"
    assert match_agent("Architekt", roster) == "agent-arch"
    assert match_agent("Prompt-Manager", roster) == "agent-pm"
    assert match_agent("T1", roster) is None
