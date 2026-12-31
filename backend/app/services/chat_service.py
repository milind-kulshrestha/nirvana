"""Chat service for managing AI agent conversations."""

import asyncio
import json
import logging
from typing import AsyncGenerator
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.message import Message
from app.models.memory_fact import MemoryFact
from app.models.user import User
from app.lib.agent.harness import InvestmentAgent, extract_memory_facts
from app.lib.agent.tool_protocol import MutationTrigger

logger = logging.getLogger(__name__)

# Max messages to replay as context
MAX_CONTEXT_MESSAGES = 20


def _assistant_metadata(
    usage: dict | None,
    thinking: str,
    tool_calls: list[dict] | None = None,
    verifier_disclosure: dict | None = None,
) -> dict | None:
    """Assistant-message metadata: usage, streamed thinking (#310), tool-call
    records (#326 — handles, not outputs; the data lives in the result store),
    and structured numeric provenance verification."""
    metadata = {}
    if usage:
        metadata["usage"] = usage
    if thinking:
        metadata["thinking"] = thinking
    if tool_calls:
        metadata["tool_calls"] = tool_calls
    if verifier_disclosure:
        metadata["verifier_disclosure"] = verifier_disclosure
    return metadata or None


def _record_tool_event(tool_calls: list[dict], event: dict) -> None:
    if event["type"] == "tool_call":
        tool_calls.append(
            {
                "tool": event.get("tool"),
                "input": event.get("input"),
                "tool_use_id": event.get("tool_use_id"),
                "activity_text": event.get("activity_text"),
                "status": "running",
            }
        )
        return
    for tc in tool_calls:
        if tc["tool_use_id"] == event.get("tool_use_id") and tc["status"] == "running":
            tc.update(
                status="done",
                render_hint=event.get("render_hint"),
                handle=event.get("handle"),
            )
            return


class ChatService:
    """Manages AI agent conversations and message persistence."""

    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id

    def get_or_create_conversation(
        self, conversation_id: int | None = None
    ) -> Conversation:
        """Get existing conversation or create a new one."""
        if conversation_id:
            conv = (
                self.db.query(Conversation)
                .filter(
                    Conversation.id == conversation_id,
                    Conversation.user_id == self.user_id,
                )
                .first()
            )
            if conv:
                return conv

        # Create new conversation
        conv = Conversation(user_id=self.user_id)
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv

    def save_user_message(
        self, conversation: Conversation, content: str, metadata: dict | None = None
    ) -> Message:
        """Save a user message to the conversation."""
        msg = Message(
            conversation_id=conversation.id,
            role="user",
            content=content,
            metadata_json=metadata,
        )
        self.db.add(msg)

        # Set conversation title from first message
        if not conversation.title:
            conversation.title = content[:100] + ("..." if len(content) > 100 else "")

        self.db.commit()
        self.db.refresh(msg)
        return msg

    def save_assistant_message(
        self, conversation: Conversation, content: str, metadata: dict | None = None
    ) -> Message:
        """Save an assistant response to the conversation."""
        msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=content,
            metadata_json=metadata,
        )
        self.db.add(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def get_conversation_messages(
        self, conversation_id: int, limit: int = MAX_CONTEXT_MESSAGES
    ) -> list[dict]:
        """Get recent messages for a conversation in provider-safe alternating format."""
        # Fetch extra rows so skipped incomplete turns don't shrink the window.
        fetch_limit = max(limit * 2, limit)
        messages = (
            self.db.query(Message)
            .filter(
                Message.conversation_id == conversation_id,
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(fetch_limit)
            .all()
        )

        # Reverse to chronological order
        messages = list(reversed(messages))

        # Convert to API message format, re-attaching component context when
        # present and preserving alternating user/assistant turns.
        api_messages: list[dict] = []
        for msg in messages:
            meta = msg.metadata_json or {}
            # An incomplete (failed) turn stays visible in the chat but is never
            # fed back to the model as a completed answer (#230, #326).
            if meta.get("status") == "incomplete":
                continue
            if msg.role not in ("user", "assistant"):
                continue
            content = msg.content
            if msg.role == "user" and meta.get("component_context"):
                content = (
                    f"{content}\n\n[Component Context: "
                    f"{json.dumps(meta['component_context'], default=str)}]"
                )
            if api_messages and api_messages[-1]["role"] == msg.role:
                api_messages[-1]["content"] = (
                    f"{api_messages[-1]['content']}\n\n{content}"
                )
            else:
                api_messages.append({"role": msg.role, "content": content})

        if len(api_messages) > limit:
            api_messages = api_messages[-limit:]
        # Strict providers (Anthropic/Bedrock) reject histories starting with assistant.
        while api_messages and api_messages[0]["role"] != "user":
            api_messages.pop(0)
        return api_messages

    def list_conversations(
        self, limit: int = 50, offset: int = 0
    ) -> list[Conversation]:
        """List user's conversations, most recent first."""
        return (
            self.db.query(Conversation)
            .filter(
                Conversation.user_id == self.user_id,
            )
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )

    def delete_conversation(self, conversation_id: int) -> bool:
        """Delete a conversation, its DB rows, and its on-disk artifacts."""
        conv = (
            self.db.query(Conversation)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == self.user_id,
            )
            .first()
        )
        if not conv:
            return False
        self.db.delete(conv)
        self.db.commit()
        self._cleanup_conversation_files(conversation_id)
        return True

    @staticmethod
    def _cleanup_conversation_files(conversation_id: int) -> None:
        """Best-effort cleanup of scratchpad, result store, log, and code_exec dirs."""
        import shutil
        from pathlib import Path
        from app.lib.agent import result_store
        from app.lib.agent.turn_logger import _default_log_dir

        nirvana_dir = Path.home() / ".nirvana"
        for file_path in (
            nirvana_dir / "scratchpad" / f"conv_{conversation_id}.jsonl",
            _default_log_dir() / f"{conversation_id}.jsonl",
        ):
            try:
                if file_path.exists():
                    file_path.unlink()
            except OSError:
                pass
        for dir_path in (
            result_store.results_dir(conversation_id),
            nirvana_dir / "code_exec" / f"conv_{conversation_id}",
        ):
            try:
                if dir_path.exists():
                    shutil.rmtree(dir_path, ignore_errors=True)
            except OSError:
                pass

    async def stream_chat(
        self,
        conversation: Conversation,
        user_content: str,
        component_context: dict | None = None,
        model: str | None = None,
        agent_slug: str | None = None,
        skill_slugs: list[str] | None = None,
        custom_instruction_slugs: list[str] | None = None,
        mcp_server_slugs: list[str] | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream a full chat turn: save user msg, get AI response, save assistant msg.

        Yields SSE-compatible event dicts.
        """
        # Persist live composition to the conversation row (overwrite each turn).
        # The harness reads these columns at turn start to assemble the prompt.
        composition_dirty = False
        if agent_slug != conversation.agent_slug:
            conversation.agent_slug = agent_slug
            composition_dirty = True
        if (skill_slugs or None) != (conversation.skill_slugs or None):
            conversation.skill_slugs = skill_slugs or None
            composition_dirty = True
        if (custom_instruction_slugs or None) != (
            conversation.custom_instruction_slugs or None
        ):
            conversation.custom_instruction_slugs = custom_instruction_slugs or None
            composition_dirty = True
        if mcp_server_slugs is not None and mcp_server_slugs != conversation.mcp_server_slugs:
            conversation.mcp_server_slugs = list(mcp_server_slugs)
            composition_dirty = True
        if model and model != conversation.model:
            conversation.model = model
            composition_dirty = True
        if composition_dirty:
            self.db.commit()

        # Build user message content
        message_content = user_content
        message_metadata = None
        if component_context:
            ctx_payload = (
                component_context.get("data")
                if isinstance(component_context, dict) and "data" in component_context
                else component_context
            )
            message_content = f"{user_content}\n\n[Component Context: {json.dumps(ctx_payload, default=str)}]"
            message_metadata = {"component_context": ctx_payload}

        # Save user message
        self.save_user_message(conversation, user_content, message_metadata)

        # Get conversation history
        messages = self.get_conversation_messages(conversation.id)

        # Ensure last message is the user's current message with full context
        if messages and messages[-1]["role"] == "user":
            messages[-1]["content"] = message_content

        # Create agent and stream response
        agent = InvestmentAgent(
            user_id=self.user_id,
            db=self.db,
            conversation_id=conversation.id,
            model=model,
            trigger=MutationTrigger.USER_TURN,
        )

        full_response = ""
        thinking = ""
        usage_data = None
        verifier_disclosure = None
        failed = False
        fail_reason = None
        fail_action = None
        completed = False
        saved = False
        tool_calls: list[dict] = []

        try:
            async for event in agent.stream_response(messages):
                if event["type"] == "token":
                    full_response += event["content"]
                elif event["type"] == "verifier_retry":
                    # Draft answer failed verification; reset before the repair pass streams.
                    full_response = ""
                    verifier_disclosure = None
                elif event["type"] == "thinking":
                    thinking += event["content"]
                elif event["type"] in ("tool_call", "tool_result"):
                    _record_tool_event(tool_calls, event)
                elif event["type"] == "done":
                    full_response = event.get("content", full_response)
                    usage_data = event.get("usage")
                    completed = True
                    # Persist completed answer immediately before end-of-turn
                    # session summary runs so a late cancel never marks it incomplete.
                    if full_response and not failed and not saved:
                        self.save_assistant_message(
                            conversation,
                            full_response,
                            metadata=_assistant_metadata(
                                usage_data, thinking, tool_calls, verifier_disclosure
                            ),
                        )
                        saved = True
                elif event["type"] == "verifier_disclosure":
                    verifier_disclosure = {
                        k: v for k, v in event.items() if k != "type"
                    }
                elif event["type"] in ("error", "incomplete", "malformed"):
                    # Mid-stream failure: the tokens so far are a partial, untrusted
                    # answer. It is kept, flagged incomplete (#326), never as a
                    # completed message, and not followed by an ordinary
                    # service-level ``done`` — the failure event is terminal (#230).
                    failed = True
                    fail_reason = (
                        event.get("message") or event.get("reason") or event["type"]
                    )
                    fail_action = event.get("action")

                yield event
        except (asyncio.CancelledError, GeneratorExit):
            if not saved and not completed and (full_response or thinking or tool_calls):
                metadata = _assistant_metadata(usage_data, thinking, tool_calls) or {}
                metadata.update(status="incomplete", reason="cancelled")
                try:
                    self.save_assistant_message(
                        conversation, full_response, metadata=metadata
                    )
                    saved = True
                except Exception as save_err:
                    logger.warning(
                        "Failed to persist cancelled partial message: %s", save_err
                    )
            raise

        # Save the assistant turn if not already persisted on `done`.
        if failed and not saved:
            # Saved even when nothing streamed: the error itself is what the
            # user needs to see, and it must survive a reload (C190).
            metadata = _assistant_metadata(usage_data, thinking, tool_calls) or {}
            metadata.update(status="incomplete", reason=str(fail_reason))
            if fail_action:
                metadata["action"] = fail_action
            self.save_assistant_message(conversation, full_response, metadata=metadata)
            saved = True
        elif full_response and not saved:
            self.save_assistant_message(
                conversation,
                full_response,
                metadata=_assistant_metadata(
                    usage_data, thinking, tool_calls, verifier_disclosure
                ),
            )
            saved = True

        # Yield final done event with conversation_id BEFORE long-term memory
        # extraction so the UI gets conversation_id without waiting on Haiku.
        if not failed:
            yield {"type": "done", "conversation_id": conversation.id}

        # Extract memory facts (best-effort, bounded input: only user text +
        # short assistant context — avoids sending 30KB reports to Haiku).
        try:
            user = self.db.query(User).filter(User.id == self.user_id).first()
            if user and user.ai_memory_enabled and full_response and not failed:
                combined = (
                    f"User: {user_content[:4000]}\n"
                    f"Assistant: {full_response[:1000]}"
                )
                result = await extract_memory_facts(
                    combined,
                    self.user_id,
                    conversation_id=conversation.id,
                    turn_log=getattr(agent, "_turn_log", None),
                )
                if result.is_success:
                    import difflib

                    existing_facts = (
                        self.db.query(MemoryFact)
                        .filter(MemoryFact.user_id == self.user_id)
                        .all()
                    )
                    for fact in result.facts:
                        ftype = fact.fact_type.value
                        content = fact.content.strip()
                        if not content:
                            continue
                        dup = next(
                            (
                                ef
                                for ef in existing_facts
                                if ef.fact_type == ftype
                                and difflib.SequenceMatcher(
                                    None, ef.content.lower(), content.lower()
                                ).ratio()
                                > 0.85
                            ),
                            None,
                        )
                        if dup is not None:
                            dup.content = content
                            dup.conversation_id = conversation.id
                        else:
                            memory = MemoryFact(
                                user_id=self.user_id,
                                conversation_id=conversation.id,
                                fact_type=ftype,
                                content=content,
                            )
                            self.db.add(memory)
                            existing_facts.append(memory)
                    self.db.commit()
        except Exception as e:
            logger.error(f"Memory extraction failed: {e}")

    async def resume_after_action(
        self,
        action_id: int,
        model: str | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Execute a confirmed pending action, then resume the agent turn.

        Fixes the GH #19 dead end: after an ``Ask``-gated action is confirmed,
        the tool runs and the agent re-enters the streaming loop so it sees the
        result and can continue its plan (follow-up tool calls, summary, etc.).

        Works in both run modes — it reuses ``ActionExecutor`` (which commits the
        mutation + StateLog) and the same scratchpad-backed harness path as
        ``stream_chat``.

        Yields SSE-compatible event dicts. The first informative event is
        ``action_executed`` (carrying the affected resource so the frontend can
        refresh stale views); the agent's continuation follows as normal
        token/tool/done events.
        """
        from app.models.pending_action import PendingAction
        from app.services.action_executor import ActionExecutor

        action = (
            self.db.query(PendingAction)
            .filter(
                PendingAction.id == action_id,
                PendingAction.user_id == self.user_id,
            )
            .first()
        )
        if not action or action.status != "pending":
            # Telemetry: make the already-processed bounce auditable so a
            # double-resume cascade (double-click, duplicate resolution) is
            # visible alongside the wait/resume transitions (#230).
            if action is not None:
                from app.lib.agent.turn_logger import TurnLogger

                TurnLogger(action.conversation_id).log_context_event(
                    "duplicate_resume_rejected",
                    action_id=action_id,
                    status=action.status,
                )
            yield {"type": "error", "message": "Action not found or already processed"}
            return

        conversation_id = action.conversation_id
        action_type = action.action_type
        tool_input = (action.action_payload or {}).get("tool_input", {})

        executor = ActionExecutor(self.db, self.user_id)
        exec_result = await executor.execute(action_id)
        action_errored = "error" in exec_result

        # Tell the frontend the action resolved so it can drop the confirm chip
        # (on success *or* failure) and refetch affected stores. ``resources`` is
        # authoritative — declared by the tool (GH #22), not inferred client-side.
        from app.lib.agent.builtin_tools import resources_for_tool

        if action_errored:
            # The confirmed tool failed. Signal the failure (clears the chip +
            # surfaces the error in the UI) and feed it back to the agent below,
            # rather than dead-ending so the user is left with a stuck card and
            # the agent never reacts (GH #28).
            yield {
                "type": "action_failed",
                "action_id": action_id,
                "action_type": action_type,
                "conversation_id": conversation_id,
                "message": exec_result["error"],
            }
        else:
            yield {
                "type": "action_executed",
                "action_id": action_id,
                "action_type": action_type,
                "resources": resources_for_tool(action_type),
                "conversation_id": conversation_id,
                "result": exec_result.get("result"),
            }

        if not conversation_id:
            # No conversation to resume into (defensive). The mutation is done.
            yield {"type": "done", "conversation_id": conversation_id}
            return

        conversation = self.get_or_create_conversation(conversation_id)

        # Replay prior turns so the resumed agent has conversation context.
        # ``stream_response`` treats ``messages[-1]`` as the user query and
        # rebuilds that turn from the resume prompt. If the proposing turn saved
        # an assistant preamble, the history ends with an assistant message —
        # trim trailing non-user turns so the real user request anchors the
        # resume (otherwise query_text is the assistant's own text and the API
        # payload gets two consecutive user turns). GH #19.
        messages = self.get_conversation_messages(conversation.id)
        while messages and messages[-1]["role"] != "user":
            messages.pop()
        if not messages:
            messages = [{"role": "user", "content": ""}]

        agent = InvestmentAgent(
            user_id=self.user_id,
            db=self.db,
            conversation_id=conversation.id,
            model=model,
            trigger=MutationTrigger.USER_TURN,
        )

        resume_context = {
            "tool_name": action_type,
            "tool_input": tool_input,
            # On failure, hand the agent the tool error (not a success result) so
            # it can apologize / retry / replan instead of dead-ending (GH #28).
            "result": json.dumps({"error": exec_result["error"]})
            if action_errored
            else exec_result.get("result"),
        }

        full_response = ""
        thinking = ""
        usage_data = None
        verifier_disclosure = None
        failed = False
        fail_reason = None
        fail_action = None
        completed = False
        saved = False
        tool_calls: list[dict] = []
        try:
            async for event in agent.stream_response(
                messages, resume_context=resume_context
            ):
                if event["type"] == "token":
                    full_response += event["content"]
                elif event["type"] == "verifier_retry":
                    # Draft answer failed verification; reset before the repair pass streams.
                    full_response = ""
                    verifier_disclosure = None
                elif event["type"] == "thinking":
                    thinking += event["content"]
                elif event["type"] in ("tool_call", "tool_result"):
                    _record_tool_event(tool_calls, event)
                elif event["type"] == "done":
                    full_response = event.get("content", full_response)
                    usage_data = event.get("usage")
                    completed = True
                elif event["type"] == "verifier_disclosure":
                    verifier_disclosure = {
                        k: v for k, v in event.items() if k != "type"
                    }
                elif event["type"] in ("error", "incomplete", "malformed"):
                    failed = True
                    fail_reason = (
                        event.get("message") or event.get("reason") or event["type"]
                    )
                    fail_action = event.get("action")
                yield event
        except (asyncio.CancelledError, GeneratorExit):
            if not saved and not completed and (full_response or thinking or tool_calls):
                metadata = _assistant_metadata(usage_data, thinking, tool_calls) or {}
                metadata.update(status="incomplete", reason="cancelled")
                try:
                    self.save_assistant_message(
                        conversation, full_response, metadata=metadata
                    )
                    saved = True
                except Exception as save_err:
                    logger.warning(
                        "Failed to persist cancelled resumed message: %s", save_err
                    )
            raise

        if failed:
            metadata = _assistant_metadata(usage_data, thinking, tool_calls) or {}
            metadata.update(status="incomplete", reason=str(fail_reason))
            if fail_action:
                metadata["action"] = fail_action
            self.save_assistant_message(conversation, full_response, metadata=metadata)
        elif full_response:
            self.save_assistant_message(
                conversation,
                full_response,
                metadata=_assistant_metadata(
                    usage_data, thinking, tool_calls, verifier_disclosure
                ),
            )

        if not failed:
            yield {"type": "done", "conversation_id": conversation.id}
