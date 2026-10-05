"""The comparison must not leak labels, hide errors, or claim unmatched wins."""

import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from benchmarks.experiments import decision_comparison as harness
from benchmarks.experiments.decision_cases import cases
from benchmarks.experiments.probe_support import write


def named(name):
    return next(case for case in cases() if case.name == name)


def clef_response(case, values):
    return {
        "answers": {
            qid: {
                "type": "choice",
                "choice": values[qid],
                "probabilities": {
                    option: float(option == values[qid])
                    for option in question["criteria"]
                },
            }
            for qid, question in case.questions.items()
        }
    }


def test_cases_have_auditable_labels_and_coverage():
    panel = cases()
    assert len({case.name for case in panel}) == len(panel)
    assert {case.task for case in panel} == {"retrieval", "identity", "change"}
    for case in panel:
        assert case.origin
        if case.task == "retrieval":
            assert set().union(*map(set, case.required_groups)) <= case.questions.keys()
            assert len(case.required_groups) <= case.limit
        else:
            assert case.expected.keys() == case.questions.keys()
            harness.decision_schema(case).model_validate(case.expected)


def test_shared_input_excludes_expected_answers_and_evaluation_metadata():
    case = named("distinct_namesake")
    shared = harness.decision_input(case)
    assert set(shared) == {"state", "questions"}
    serialized = json.dumps(shared)
    assert case.name not in serialized and case.origin not in serialized
    assert "expected" not in serialized and "required_groups" not in serialized
    assert shared["state"]["participants"][0]["reviewed_name"] == "Rosa"
    assert "different person" in serialized


def test_retrieval_accepts_alternative_support_and_reports_missing_aspects():
    case = named("duplicate_support")
    first = {"M001": "include", "M002": "include", "M003": "exclude", "M004": "include"}
    second = {**first, "M001": "exclude", "M003": "include"}
    assert harness.assess(case, first)["passed"]
    assert harness.assess(case, second)["passed"]
    redundant = {**first, "M003": "include", "M004": "exclude"}
    assessed = harness.assess(case, redundant)
    assert not assessed["passed"]
    assert assessed["missing_aspects"] == [["M004"]]
    assert assessed["redundant_selections"] == 1
    assert harness.assess(case, {key: "include" for key in first})["over_limit"]
    empty = named("no_support")
    assert harness.assess(empty, {key: "exclude" for key in empty.questions})["passed"]
    assert not harness.assess(empty, {key: "include" for key in empty.questions})[
        "passed"
    ]


@pytest.mark.parametrize(
    "mutation", ["missing", "extra", "choice", "nan", "sum", "argmax"]
)
def test_clef_rejects_broken_contracts(mutation):
    case = named("distinct_namesake")
    response = clef_response(case, case.expected)
    answer = response["answers"]["identity"]
    if mutation == "missing":
        response["answers"].clear()
    elif mutation == "extra":
        response["answers"]["unexpected"] = deepcopy(answer)
    elif mutation == "choice":
        answer["choice"] = "invented-id"
    elif mutation == "nan":
        answer["probabilities"]["new"] = float("nan")
    elif mutation == "sum":
        answer["probabilities"]["new"] = 0.5
    else:
        answer["choice"] = "noah"
    with pytest.raises(ValueError):
        harness.parse_clef(case, response)


@pytest.mark.asyncio
async def test_models_receive_identical_decision_state_and_one_request(tmp_path):
    case = named("quoted_person_not_speaker")
    llm = SimpleNamespace(
        call_structured=AsyncMock(return_value=case.expected),
        context_window_tokens=65536,
    )
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=clef_response(case, case.expected))

    async with httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(respond)
    ) as http:
        gemma = await harness.infer(
            case, "gemma_decisions", llm, http, "clef-flash", tmp_path
        )
        clef = await harness.infer(
            case, "clef_decisions", llm, http, "clef-flash", tmp_path
        )
    assert gemma == clef == case.expected
    args, kwargs = llm.call_structured.call_args
    shared = json.loads(args[1])
    assert shared == {key: requests[0][key] for key in ("state", "questions")}
    assert kwargs["max_retries"] == 1
    assert len(requests) == llm.call_structured.call_count == 1
    assert harness.call_metrics(tmp_path)["server_seconds"] is None


@pytest.mark.asyncio
async def test_clef_transport_failure_is_recorded_without_retry(tmp_path):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(503, json={"error": "Unavailable"})

    async with httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(respond)
    ) as http:
        with pytest.raises(httpx.HTTPStatusError):
            await harness.infer(
                named("distinct_namesake"),
                "clef_decisions",
                None,
                http,
                "clef-flash",
                tmp_path,
            )
    assert len(requests) == 1
    metrics = harness.call_metrics(tmp_path)
    assert metrics["requests"] == metrics["transport_failures"] == 1
    assert metrics["input_tokens"] is None
    record = json.loads((tmp_path / "requests/systemone.json").read_text())
    assert record["http_status"] == 503 and record["response_text"]


@pytest.mark.asyncio
async def test_cancelled_native_request_is_not_left_running(tmp_path):
    async def respond(request):
        await asyncio.sleep(1)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(respond)
    ) as http:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.02):
                await harness.infer(
                    named("distinct_namesake"),
                    "clef_decisions",
                    None,
                    http,
                    "clef-flash",
                    tmp_path,
                )
    metrics = harness.call_metrics(tmp_path)
    assert metrics["requests"] == metrics["cancelled"] == 1
    assert metrics["unfinished"] == 0


def test_summary_does_not_count_failed_or_missing_pairs_as_wins():
    rows = [
        {
            "trial": 1,
            "case": "matched",
            "task": "identity",
            "arm": "gemma_decisions",
            "status": "complete",
            "assessment": {"passed": False},
            "seconds": 2,
        },
        {
            "trial": 1,
            "case": "matched",
            "task": "identity",
            "arm": "clef_decisions",
            "status": "complete",
            "assessment": {"passed": True},
            "seconds": 1,
        },
        {
            "trial": 1,
            "case": "missing",
            "task": "identity",
            "arm": "clef_decisions",
            "status": "complete",
            "assessment": {"passed": True},
            "seconds": 1,
        },
        {
            "trial": 1,
            "case": "error",
            "task": "identity",
            "arm": "gemma_decisions",
            "status": "failed",
            "seconds": 3,
        },
        {
            "trial": 1,
            "case": "error",
            "task": "identity",
            "arm": "clef_decisions",
            "status": "complete",
            "assessment": {"passed": True},
            "seconds": 1,
        },
    ]
    summary = harness.summarize(rows, planned=6)
    comparison = summary["comparisons"][0]
    assert comparison["matched_pairs"] == 1 and comparison["wins"] == ["matched"]
    assert summary["attempted"] == 5 and summary["complete"] == 4


def test_schedule_has_pipeline_controls_only_for_retrieval_and_alternates():
    panel = [
        named("complementary"),
        named("distinct_namesake"),
        named("rescheduled_same_task"),
    ]
    work = harness.schedule(panel, harness.ARMS, 2)
    assert len(work) == 14
    assert [
        arm for trial, case, arm in work if case.name == "complementary" and trial == 0
    ] == list(harness.ARMS)
    assert [
        arm for trial, case, arm in work if case.name == "complementary" and trial == 1
    ] == list(reversed(harness.ARMS))
    assert all(
        case.task == "retrieval" for _, case, arm in work if arm == "gemma_pipeline"
    )


def test_grouped_schedule_keeps_models_resident_and_reverses_each_repeat():
    panel = [named("complementary"), named("distinct_namesake")]
    work = harness.schedule(panel, harness.ARMS, 2, "grouped")
    assert [arm.startswith("clef") for trial, _, arm in work if trial == 0] == [
        False,
        False,
        False,
        True,
        True,
    ]
    assert [arm.startswith("clef") for trial, _, arm in work if trial == 1] == [
        True,
        True,
        False,
        False,
        False,
    ]


def test_recorded_evidence_roundtrips_without_label_leakage(tmp_path):
    case = named("complementary")
    path = tmp_path / "native.json"
    from mycelium.structured_outputs import complementary_selection_model

    request = {
        "format": complementary_selection_model(
            case.questions, case.limit
        ).model_json_schema(),
        "messages": [
            {"role": "system", "content": "Saved selector"},
            {
                "role": "user",
                "content": "CURRENT REQUEST\n"
                + case.state["request"]
                + "\n\nCANDIDATE MEMORY RECORDS\n"
                + json.dumps(case.state["evidence"]),
            },
        ],
    }
    write(path, {"request": request})
    loaded = harness.recorded_selection(path, case.required_groups, ["M002"])
    assert harness.decision_input(loaded) == harness.decision_input(case)
    assert loaded.optional_records == ("M002",)
    assert harness.assess(
        loaded,
        {"M001": "include", "M002": "include", "M003": "include", "M004": "include"},
    )["over_limit"]
    with pytest.raises(ValueError, match="recorded candidates"):
        harness.recorded_selection(path, [("invented",)])
    altered = deepcopy(case.state["evidence"])
    altered["important_context"] = "Must not be silently dropped by the adapter"
    request["messages"][1]["content"] = (
        "CURRENT REQUEST\nQuestion\n\nCANDIDATE MEMORY RECORDS\n" + json.dumps(altered)
    )
    write(path, {"request": request})
    with pytest.raises(ValueError, match="without changing"):
        harness.recorded_selection(path, case.required_groups)


def test_metrics_keep_missing_server_measurements_null(tmp_path):
    write(
        tmp_path / "requests/call.json",
        {
            "status": "complete",
            "response": {"usage": {"input_tokens": 25, "output_tokens": 0}},
        },
    )
    metrics = harness.call_metrics(tmp_path)
    assert metrics["input_tokens"] == 25 and metrics["output_tokens"] == 0
    assert metrics["server_seconds"] is metrics["load_seconds"] is None


def test_preflight_rejects_unavailable_models_and_unsupported_server():
    environment = {
        "version": {"version": "0.32.15"},
        "models": {"models": [{"name": "gemma4:12b"}, {"name": "clef-flash:latest"}]},
    }
    with pytest.raises(ValueError, match="0.35.1"):
        harness.check_inventory(environment, harness.ARMS, "gemma4:12b", "clef-flash")
    environment["version"]["version"] = "0.35.1"
    harness.check_inventory(environment, harness.ARMS, "gemma4:12b", "clef-flash")
    with pytest.raises(ValueError, match="not installed"):
        harness.check_inventory(environment, harness.ARMS, "gemma4:12b", "missing")


@pytest.mark.asyncio
async def test_current_selector_control_keeps_its_prompt_and_maps_ids(tmp_path):
    case = named("complementary")
    llm = SimpleNamespace(
        context_window_tokens=65536,
        call_structured=AsyncMock(
            return_value={
                "selected_ids": ["M001", "M003", "M004"],
                "supported_aspects": ["location", "time", "equipment"],
                "remaining_gaps": [],
            }
        ),
    )
    answers = await harness.infer(
        case, "gemma_pipeline", llm, None, "clef-flash", tmp_path
    )
    assert harness.assess(case, answers)["passed"]
    assert llm.call_structured.call_count == 1
    args, kwargs = llm.call_structured.call_args
    assert "Select a complementary set" in args[0]
    assert "supported_aspects" in args[2].model_json_schema()["properties"]
    assert kwargs["max_retries"] == 1


@pytest.mark.asyncio
async def test_call_budget_persists_partial_results_without_starting_another_call(
    tmp_path, monkeypatch
):
    def respond(request):
        return httpx.Response(200, json={"models": []})

    http = httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(respond)
    )
    monkeypatch.setattr(harness.httpx, "AsyncClient", lambda **kwargs: http)
    monkeypatch.setattr(
        harness,
        "inventory",
        AsyncMock(
            return_value={
                "version": {"version": "0.35.1"},
                "models": {
                    "models": [
                        {"name": "gemma4:12b"},
                        {"name": "clef-flash:latest"},
                    ]
                },
            }
        ),
    )
    sdk = SimpleNamespace(_client=SimpleNamespace(aclose=AsyncMock()))
    monkeypatch.setattr(
        harness, "OllamaClient", lambda **kwargs: SimpleNamespace(client=sdk)
    )
    calls = []

    async def infer(case, arm, llm, client, model, directory):
        calls.append(arm)
        write(directory / "requests/call.json", {"status": "complete", "response": {}})
        return case.expected

    monkeypatch.setattr(harness, "infer", infer)
    args = harness.parser().parse_args(
        [
            "--case",
            "distinct_namesake",
            "--arms",
            "gemma_decisions",
            "clef_decisions",
            "--max-calls",
            "1",
            "--output",
            str(tmp_path / "run"),
        ]
    )
    root = await harness.run(args)
    summary = json.loads((root / "summary.json").read_text())
    assert len(calls) == 1 and summary["status"] == "budget_exhausted"
    assert summary["attempted"] == summary["complete"] == 1 and summary["planned"] == 2
    assert summary["comparisons"][0]["matched_pairs"] == 0
