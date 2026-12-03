"""Shared, bounded response generation for chat and Myco runs."""

from dataclasses import asdict
from ollama import web_fetch, web_search
from mycelium.budget import count_message_tokens, ContextBudgetError
from mycelium.memory_tools import MEMORY_TOOL_DEFINITIONS, MemoryToolset
from mycelium.operations import MemoryEvidence, MemoryWorkspace, RetrievalRequest
from mycelium.prompting import render_prompt
from mycelium.evidence_budget import fit_memory_evidence
from mycelium.evidence_rendering import render_memory_workspace

def chat_history_messages(record: dict, current_message: str) -> list[dict[str, str]]:
    messages = []
    for item in record.get("transcript", []):
        role = item.get("role")
        content = item.get("content", "")
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": current_message})
    return messages


def _assistant_system_prompt() -> str:
    return render_prompt(
        "assistant/memory_agent.system.jinja",
        response_instructions=render_prompt(
            "assistant/chat_response.instructions.jinja"
        ),
    )


def build_chat_prompt(
    record: dict,
    current_message: str,
    evidence: MemoryEvidence,
    *,
    budget_tokens: int,
    workspace_search_limit: int,
    workspace_evidence_budget_tokens: int,
    system_instructions: str = "",
) -> tuple[list[dict[str, str]], MemoryEvidence, str]:
    """Fit system, current request, recent transcript, and memory under one budget."""
    if budget_tokens <= 0:
        raise ValueError("Assistant prompt budget must be positive")
    history = chat_history_messages(record, current_message)[:-1]
    recent_start = max(0, len(history) - 4)
    while recent_start < len(history) and history[recent_start]["role"] != "user":
        recent_start += 1
    selected_history = history[recent_start:]
    selected_evidence = MemoryEvidence(
        more_available=evidence.more_available
        or bool(evidence.records or evidence.sources)
    )

    def assemble(
        prompt_history: list[dict[str, str]],
        prompt_evidence: MemoryEvidence,
        user_content: str,
    ) -> list[dict[str, str]]:
        workspace = MemoryWorkspace(
            revision=0,
            request=user_content,
            evidence=prompt_evidence,
            operations=(),
            remaining_searches=workspace_search_limit,
            remaining_evidence_tokens=workspace_evidence_budget_tokens,
        )
        request = render_prompt(
            "assistant/memory_request.user.jinja",
            memory_evidence=render_memory_workspace(workspace, include_request=False),
            user_request=user_content,
        )
        return [
            {"role": "system", "content": system_instructions or _assistant_system_prompt()},
            *prompt_history,
            {"role": "user", "content": request},
        ]

    messages = assemble(selected_history, selected_evidence, current_message)
    while selected_history and count_message_tokens(messages) > budget_tokens:
        selected_history.pop(0)
        while selected_history and selected_history[0]["role"] != "user":
            selected_history.pop(0)
        messages = assemble(selected_history, selected_evidence, current_message)

    if count_message_tokens(messages) > budget_tokens:
        raise ContextBudgetError(
            "The current request exceeds the assistant context budget; shorten or split it"
        )

    selected_evidence = fit_memory_evidence(
        evidence,
        lambda trial: (
            count_message_tokens(assemble(selected_history, trial, current_message))
            <= budget_tokens
        ),
    )
    messages = assemble(selected_history, selected_evidence, current_message)

    older = history[:recent_start]
    turn_starts = [i for i, item in enumerate(older) if item["role"] == "user"]
    for start in reversed(turn_starts):
        trial_history = [*older[start:], *selected_history]
        trial = assemble(trial_history, selected_evidence, current_message)
        if count_message_tokens(trial) > budget_tokens:
            break
        messages = trial

    return messages, selected_evidence, current_message


async def generate(mem, session_id, record, request, *, extra_tools=None, system_instructions=""):
    prompt_budget = min(
        mem.config.context_budget_tokens,
        mem.config.llm.context_window_tokens
        - (
            max(4096, mem.config.llm.reasoning_output_tokens)
            if mem.config.llm.reasoning_enabled
            else 4096
        )
        - 3072,
    )
    tool_evidence_budget = mem.config.retrieval.tool_evidence_budget_tokens
    if tool_evidence_budget >= prompt_budget:
        raise ValueError(
            "Memory tool evidence budget must be smaller than the assistant prompt budget"
        )
    # Reserve output, schema/tool envelopes, and room for tool evidence.
    initial_prompt_budget = prompt_budget - tool_evidence_budget - (extra_tools.remaining + 2000 if extra_tools else 0)
    preflight_messages, _, _ = build_chat_prompt(
        record,
        request,
        MemoryEvidence(),
        budget_tokens=initial_prompt_budget,
        workspace_search_limit=mem.config.retrieval.tool_search_limit,
        workspace_evidence_budget_tokens=tool_evidence_budget,
        system_instructions=system_instructions,
    )
    retrieval_query = render_prompt(
        "assistant/retrieval_query.user.jinja",
        chat_topic=record["query"],
        recent_thread="\n".join(
            f"{item['role']}: {item['content']}"
            for item in preflight_messages[1:-1]
        ),
        no_prior_turns="(no prior turns)",
        user_message=request,
    )
    retrieval = await mem.retrieve_context(
        RetrievalRequest(
            query=retrieval_query,
            budget_tokens=initial_prompt_budget,
            session_id=session_id,
        )
    )
    messages, initial_evidence, fitted_request = build_chat_prompt(
        record,
        request,
        retrieval.evidence,
        budget_tokens=initial_prompt_budget,
        workspace_search_limit=mem.config.retrieval.tool_search_limit,
        workspace_evidence_budget_tokens=tool_evidence_budget,
        system_instructions=system_instructions,
    )
    memory_tools = MemoryToolset(
        mem.retriever,
        result_limit=mem.config.retrieval.tool_result_limit,
        search_limit=mem.config.retrieval.tool_search_limit,
        evidence_budget_tokens=tool_evidence_budget,
        request=fitted_request,
        initial_evidence=initial_evidence,
    )
    current_request = render_prompt(
        "assistant/current_request.user.jinja", user_request=fitted_request
    )
    async def run_tool(name, arguments):
        result = await memory_tools.run(name, arguments)
        if result is not None or extra_tools is None:
            return result
        return await extra_tools.run(name, arguments)

    chat_response = await mem.llm.call_messages(
        messages,
        num_ctx=mem.config.llm.context_window_tokens,
        max_tool_rounds=mem.config.max_tool_rounds,
        tool_definitions=[*MEMORY_TOOL_DEFINITIONS, *(extra_tools.definitions if extra_tools else [web_search, web_fetch])],
        tool_runner=run_tool,
        max_retries=1 if extra_tools else 3,
        replaceable_context_message_index=len(messages) - 1,
        replacement_context_content=current_request,
    )
    response_text = chat_response.content
    if not response_text.strip():
        raise ValueError("The assistant finished without a response; inspect the run and retry explicitly")
    tool_events = [asdict(event) for event in chat_response.tool_events]
    memory_workspace = asdict(memory_tools.workspace.snapshot)
    loaded_page_meta = [
        {
            "slug": p.slug,
            "title": p.title,
            "version": p.version,
        }
        for p in retrieval.page_references
        if p.entity_id
        in {entity_id for record in initial_evidence.records
            for entity_id in (record.subject_entity_id, *(s.entity_id for s in record.subjects))}
    ]
    return {
        "content": response_text,
        "loaded_pages": loaded_page_meta,
        "tool_events": tool_events,
        "retrieval_trace": retrieval.trace,
        "memory_workspace": memory_workspace,
    }
