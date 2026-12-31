"""Layered system prompt composition for agent conversations."""

from app.lib.agent.prompts import (
    persona_layer,
    session_layer,
    system_layer,
    user_layer,
)


def compose_system_prompt(
    *,
    conversation,
    memory_facts: list[dict] | None = None,
    denied_tools: set[str] | frozenset[str] | None = None,
) -> str:
    """Assemble the layered system prompt from a Conversation row + memory.

    Each call reads the agent / skill / custom-instruction files *fresh* so
    on-disk edits (the Phase 4 "live composition" model) propagate to the
    next turn without a restart.

    Layer order:
      * Agent-bound:  ``system → persona → user → session``
      * Agent-less:   ``system → user → session`` (skip persona entirely)

    Missing referenced files are dropped silently (per plan): a deleted
    agent falls back to the agent-less path; missing skill / instruction
    slugs are simply not in the catalog or section.

    Returns the joined prompt string. See :func:`compose_system_prompt_parts`
    for the ordered per-layer breakdown used by context-composition telemetry
    (#257) — the joined string is exactly ``"\\n\\n".join(parts)``.
    """
    return "\n\n".join(
        text
        for _name, text in compose_system_prompt_parts(
            conversation=conversation,
            memory_facts=memory_facts,
            denied_tools=denied_tools,
        )
    )


def compose_system_prompt_parts(
    *,
    conversation,
    memory_facts: list[dict] | None = None,
    denied_tools: set[str] | frozenset[str] | None = None,
) -> list[tuple[str, str]]:
    """Assemble the layered system prompt and return its ordered parts (#257).

    Same composition logic and layer order as :func:`compose_system_prompt`,
    but returns ``[(name, text), ...]`` so the harness can attribute input
    tokens to each layer (stable system prefix vs persona/skills vs memory vs
    session) for the per-call context-composition telemetry. The names are
    stable telemetry keys:

    * ``"system"``  — stable framework layer (tool docs, policies)
    * ``"persona"`` — agent body + skill catalog (agent-bound only)
    * ``"memory"``  — long-term memory facts (only when non-empty)
    * ``"session"`` — date + custom instructions + session summary

    Empty layers are omitted (matching ``compose_system_prompt``'s conditional
    appends), so joining the returned texts with ``"\\n\\n"`` reproduces the
    exact string ``compose_system_prompt`` returns.
    """
    # Lazy imports — keep the harness module importable even if file layer
    # is absent (e.g. tests that monkey-patch).
    from app.lib.files import agents as files_agents
    from app.lib.files import instructions as files_ci
    from app.lib.files import skills as files_skills
    from app.lib.files.base import SlugError

    agent_slug = getattr(conversation, "agent_slug", None) if conversation else None
    skill_slugs = (
        list(getattr(conversation, "skill_slugs", None) or []) if conversation else []
    )
    ci_slugs = (
        list(getattr(conversation, "custom_instruction_slugs", None) or [])
        if conversation
        else []
    )
    session_memory = (
        getattr(conversation, "session_memory", None) if conversation else None
    )
    session_summary = None
    session_key_facts = None
    if isinstance(session_memory, dict):
        session_summary = session_memory.get("summary")
        raw_kf = session_memory.get("key_facts")
        if isinstance(raw_kf, list) and raw_kf:
            session_key_facts = [str(f) for f in raw_kf if str(f).strip()]

    # Resolve agent (may be missing → fall through to agent-less branch).
    agent = None
    if agent_slug:
        try:
            agent = files_agents.get_agent(agent_slug)
        except SlugError:
            agent = None

    # Per-conversation skill catalog: filter the on-disk skill list by the
    # slugs the user enabled for this thread. Missing skills drop silently.
    skill_catalog: list[dict] = []
    if agent and skill_slugs:
        for slug in skill_slugs:
            try:
                skill = files_skills.get_skill(slug)
            except SlugError:
                continue
            if skill is not None:
                skill_catalog.append(skill.catalog_entry())

    # Custom instruction bodies — survive without an agent.
    ci_bodies: list[str] = []
    for slug in ci_slugs:
        try:
            ci = files_ci.get_instruction(slug)
        except SlugError:
            continue
        if ci is not None:
            ci_bodies.append(ci.body)

    # Resolve active skill slugs for dynamic prompt pruning.
    available_skill_slugs: set[str] | None = None
    if agent is not None:
        available_skill_slugs = {entry["slug"] for entry in skill_catalog}
    else:
        available_skill_slugs = {s.slug for s in files_skills.list_skills()}

    effective_denied = set(denied_tools or ())
    if not available_skill_slugs:
        effective_denied.add("skill")

    parts: list[tuple[str, str]] = [
        (
            "system",
            system_layer(
                denied_tools=effective_denied or None,
                available_skill_slugs=available_skill_slugs,
            ),
        )
    ]
    if agent is not None:
        parts.append(
            (
                "persona",
                persona_layer(agent_body=agent.body, skill_catalog=skill_catalog),
            )
        )
    user_section = user_layer(memory_facts=memory_facts or [])
    if user_section:
        parts.append(("memory", user_section))
    parts.append(
        (
            "session",
            session_layer(
                custom_instruction_bodies=ci_bodies,
                session_summary=session_summary,
                session_key_facts=session_key_facts,
            ),
        )
    )
    return parts
