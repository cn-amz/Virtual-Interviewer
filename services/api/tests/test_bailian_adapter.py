import pytest

from app.integrations.bailian.omni_realtime import BailianRealtimeAdapter, BailianRealtimeConfig
from app.interview_ledger import InterviewLedger


class FakeRealtimeSocket:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed = False
        self.incoming: list[str] = []

    async def send(self, payload: str):
        import json

        self.sent.append(json.loads(payload))

    async def close(self):
        self.closed = True

    async def recv(self):
        if not self.incoming:
            raise RuntimeError("no incoming events")
        return self.incoming.pop(0)


class FakeWebSocketFactory:
    def __init__(self):
        self.socket = FakeRealtimeSocket()
        self.url = ""
        self.additional_headers: dict[str, str] = {}

    async def __call__(self, url: str, additional_headers: dict[str, str]):
        self.url = url
        self.additional_headers = additional_headers
        return self.socket


def test_adapter_requires_api_key():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key=None, model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    with pytest.raises(RuntimeError, match="DASHSCOPE_API_KEY"):
        adapter.validate_ready()


def test_adapter_accepts_valid_config():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    adapter.validate_ready()


def test_adapter_exposes_interviewer_system_prompt():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    assert "技术面试官" in adapter.system_prompt
    assert "不是通用 AI 助手" in adapter.system_prompt


def test_adapter_includes_job_specific_direction_and_focus():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(
            api_key="sk-test",
            model="qwen3.5-omni-plus-realtime",
            url="wss://example.com",
            role_direction="电机与伺服控制",
            interview_focus=("FOC/PID", "振动抑制"),
            initial_prompt="只验证候选人的真实代码职责。",
        )
    )

    assert "电机与伺服控制" in adapter.system_prompt
    assert "FOC/PID、振动抑制" in adapter.system_prompt
    assert "只验证候选人的真实代码职责" in adapter.system_prompt


def test_adapter_includes_raw_jd_and_saved_question_strategy():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(
            api_key="sk-test",
            model="qwen3.5-omni-plus-realtime",
            url="wss://example.com",
            target_role="多模态应用工程师",
            job_description_text="负责多模态检索、RAG 评估与线上效果优化。",
            question_strategy=("追问检索指标", "核验线上优化证据"),
        )
    )

    assert "负责多模态检索、RAG 评估与线上效果优化" in adapter.system_prompt
    assert "追问检索指标、核验线上优化证据" in adapter.system_prompt


def test_adapter_maps_bailian_server_events():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    assert adapter.map_server_event(
        {
            "type": "response.audio_transcript.delta",
            "response_id": "resp_3",
            "item_id": "item_8",
            "delta": "继续说",
        }
    ) == [
        {
            "type": "assistant.text.delta",
            "text": "继续说",
            "turn_id": "resp_3",
            "item_id": "item_8",
            "response_id": "resp_3",
            "is_final": False,
            "source": "provider",
        }
    ]
    assert adapter.map_server_event({"type": "response.audio.delta", "delta": "AAAA"}) == [
        {"type": "assistant.audio.chunk", "mime_type": "audio/pcm", "sample_rate": 24000, "data": "AAAA"}
    ]
    assert adapter.map_server_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "item_id": "item_7",
            "transcript": "我的项目是...",
        }
    ) == [
        {
            "type": "transcript.item",
            "speaker": "candidate",
            "text": "我的项目是...",
            "turn_id": "item_7",
            "item_id": "item_7",
            "is_final": True,
            "source": "provider_asr",
        }
    ]
    assert adapter.map_server_event({"type": "error", "error": {"message": "bad request"}}) == [
        {"type": "realtime.error", "message": "bad request"}
    ]


@pytest.mark.asyncio
async def test_receive_events_reads_and_maps_one_server_event():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()
    factory.socket.incoming.append('{"type":"response.audio_transcript.delta","delta":"追问"}')

    events = await adapter.receive_events()

    assert events == [
        {
            "type": "assistant.text.delta",
            "text": "追问",
            "turn_id": "local-assistant-1",
            "is_final": False,
            "source": "provider",
        }
    ]


@pytest.mark.asyncio
async def test_connect_opens_websocket_and_updates_session():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )

    await adapter.connect()

    assert factory.url == "wss://example.com?model=qwen3.5-omni-plus-realtime"
    assert factory.additional_headers == {"Authorization": "Bearer sk-test"}
    assert factory.socket.sent[0]["type"] == "session.update"
    assert factory.socket.sent[0]["session"]["input_audio_format"] == "pcm"
    assert "技术面试官" in factory.socket.sent[0]["session"]["instructions"]


@pytest.mark.asyncio
@pytest.mark.parametrize("model, expected", [
    ("qwen3.5-omni-plus-realtime", "semantic_vad"),
    ("qwen3.5-omni-flash-realtime", "semantic_vad"),
    ("qwen3-omni-flash-realtime", "server_vad"),
])
async def test_connect_uses_supported_semantic_vad_and_preserves_opening_question(model, expected):
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model=model, url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()
    session = factory.socket.sent[0]["session"]
    assert session["turn_detection"] == {
        "type": expected, "threshold": 0.5, "silence_duration_ms": 800,
    }
    opening = adapter.start_events()[1]["text"]
    assert opening in session["instructions"]
    assert "当前问题" in session["instructions"]
    assert "背景人声" in session["instructions"]
    assert "不计为回答" in session["instructions"]


def test_start_events_include_self_introduction_question():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    events = adapter.start_events()

    assert events[0]["type"] == "session.ready"
    assert events[1]["type"] == "assistant.text.delta"
    assert "自我介绍" in events[1]["text"]


@pytest.mark.asyncio
async def test_connect_raises_runtime_error_without_api_key():
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key=None, model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )

    with pytest.raises(RuntimeError, match="DASHSCOPE_API_KEY"):
        await adapter.connect()


@pytest.mark.asyncio
async def test_send_audio_start_raises_not_implemented():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    events = await adapter.send_audio_start("audio/webm", 48000)

    assert events[0]["type"] == "realtime.error"
    assert "16 kHz PCM" in events[0]["message"]


@pytest.mark.asyncio
async def test_send_audio_start_accepts_pcm16():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    events = await adapter.send_audio_start("audio/pcm", 16000)

    assert events == [{"type": "audio.started", "mode": "bailian", "mime_type": "audio/pcm", "sample_rate": 16000}]


@pytest.mark.asyncio
async def test_text_input_uses_local_low_cost_interviewer_path():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    events = await adapter.handle_text("我通过ROS2完成机械臂运动控制。")

    assert any(event["type"] == "transcript.item" and event["speaker"] == "candidate" for event in events)
    assert any(event["type"] == "assistant.text.delta" for event in events)
    assert any(event == {"type": "text.mode", "mode": "local-low-cost"} for event in events)
    assert len(factory.socket.sent) == 1

    next_events = await adapter.handle_text("我负责优化轨迹稳定性。")
    first_reply = next(event["text"] for event in events if event["type"] == "assistant.text.delta")
    second_reply = next(event["text"] for event in next_events if event["type"] == "assistant.text.delta")
    assert first_reply != second_reply


@pytest.mark.asyncio
async def test_send_audio_chunk_raises_not_implemented():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    events = await adapter.send_audio_chunk("dGVzdA==", "audio/pcm")

    assert events == []
    assert factory.socket.sent[-1] == {"type": "input_audio_buffer.append", "audio": "dGVzdA=="}


@pytest.mark.asyncio
async def test_send_audio_stop_raises_not_implemented():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    events = await adapter.send_audio_stop()

    assert events == [{"type": "audio.stopped", "mode": "bailian"}]
    assert factory.socket.sent == [factory.socket.sent[0]]


@pytest.mark.asyncio
async def test_close_does_not_raise():
    factory = FakeWebSocketFactory()
    adapter = BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com"),
        websocket_connect=factory,
    )
    await adapter.connect()

    await adapter.close()

    assert factory.socket.closed is True


def _adapter():
    return BailianRealtimeAdapter(
        BailianRealtimeConfig(api_key="sk-test", model="qwen3.5-omni-plus-realtime", url="wss://example.com")
    )


def test_adapter_preserves_whitelisted_lifecycle_metadata():
    adapter = _adapter()

    assert adapter.map_server_event(
        {
            "type": "input_audio_buffer.speech_stopped",
            "event_id": "evt_1",
            "item_id": "item_a",
            "audio_end_ms": 2400,
        }
    ) == [
        {
            "type": "bailian.event",
            "event": "input_audio_buffer.speech_stopped",
            "event_id": "evt_1",
            "item_id": "item_a",
            "audio_end_ms": 2400,
        }
    ]
    assert adapter.map_server_event(
        {
            "type": "input_audio_buffer.committed",
            "event_id": "evt_3",
            "item_id": "item_b",
            "previous_item_id": "item_a",
        }
    ) == [
        {
            "type": "bailian.event",
            "event": "input_audio_buffer.committed",
            "event_id": "evt_3",
            "item_id": "item_b",
            "previous_item_id": "item_a",
        }
    ]


def test_adapter_maps_nested_response_id_for_response_lifecycle():
    adapter = _adapter()

    assert adapter.map_server_event(
        {"type": "response.created", "event_id": "evt_4", "response": {"id": "resp_9", "status": "in_progress"}}
    ) == [
        {
            "type": "bailian.event",
            "event": "response.created",
            "event_id": "evt_4",
            "response_id": "resp_9",
        }
    ]
    assert adapter.map_server_event(
        {"type": "response.done", "event_id": "evt_5", "response": {"id": "resp_9", "status": "completed"}}
    ) == [
        {"type": "bailian.event", "event": "response.done", "event_id": "evt_5", "response_id": "resp_9"}
    ]


def test_adapter_keeps_zero_audio_offsets():
    adapter = _adapter()

    assert adapter.map_server_event(
        {"type": "input_audio_buffer.speech_started", "audio_start_ms": 0, "audio_end_ms": 0}
    ) == [
        {
            "type": "bailian.event",
            "event": "input_audio_buffer.speech_started",
            "audio_start_ms": 0,
            "audio_end_ms": 0,
        }
    ]


def test_adapter_tolerates_malformed_lifecycle_metadata():
    adapter = _adapter()

    # bool, negative, non-string, and non-int values are all rejected without error.
    assert adapter.map_server_event(
        {
            "type": "input_audio_buffer.speech_started",
            "event_id": 123,
            "item_id": "",
            "audio_start_ms": True,
            "audio_end_ms": -5,
        }
    ) == [{"type": "bailian.event", "event": "input_audio_buffer.speech_started"}]
    assert adapter.map_server_event(
        {
            "type": "input_audio_buffer.speech_stopped",
            "event_id": "evt_2",
            "item_id": "item_a",
            "audio_start_ms": "2500",
            "audio_end_ms": 3.5,
        }
    ) == [
        {
            "type": "bailian.event",
            "event": "input_audio_buffer.speech_stopped",
            "event_id": "evt_2",
            "item_id": "item_a",
        }
    ]


def test_adapter_bailian_event_without_metadata_stays_compatible():
    adapter = _adapter()

    assert adapter.map_server_event({"type": "response.created"}) == [
        {"type": "bailian.event", "event": "response.created"}
    ]
    assert adapter.map_server_event({"type": "session.updated"}) == [
        {"type": "bailian.event", "event": "session.updated"}
    ]


@pytest.mark.parametrize("response", [None, [], "invalid", {"id": 7}, {"id": ""}])
def test_adapter_ignores_malformed_nested_response(response):
    assert _adapter().map_server_event({"type": "response.done", "response": response}) == [
        {"type": "bailian.event", "event": "response.done"}
    ]


def test_integrated_trace_correlates_and_keeps_only_transcript_evidence():
    adapter = _adapter()
    ledger = InterviewLedger("iv_trace", "demo", "demo", "jd", authoritative_asr="provider_asr")

    synthetic = [
        {"type": "input_audio_buffer.speech_started", "event_id": "evt_1", "item_id": "item_a", "audio_start_ms": 0},
        {"type": "input_audio_buffer.speech_stopped", "event_id": "evt_2", "item_id": "item_a", "audio_end_ms": 2400},
        {"type": "input_audio_buffer.committed", "event_id": "evt_3", "item_id": "item_a"},
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "item_id": "item_a",
            "transcript": "我用 ROS2 做了机械臂运动控制。",
        },
        {
            "type": "response.created", "event_id": "evt_4",
            "response": {"id": "resp_x", "status": "in_progress", "output": [{"audio": "private-audio"}]},
            "session": {"instructions": "private-instructions"},
            "audio": "private-audio", "instructions": "private-instructions",
        },
        {
            "type": "response.audio_transcript.delta",
            "response_id": "resp_x",
            "item_id": "item_c",
            "delta": "请说说你在插值算法上的取舍。",
        },
        {"type": "response.done", "event_id": "evt_5", "response": {"id": "resp_x", "status": "completed"}},
    ]

    for raw in synthetic:
        for mapped in adapter.map_server_event(raw):
            ledger.record("provider", mapped)

    payload = ledger.payload()
    events = [entry["event"] for entry in payload["events"]]

    committed = next(e for e in events if e.get("event") == "input_audio_buffer.committed")
    speech_stopped = next(e for e in events if e.get("event") == "input_audio_buffer.speech_stopped")
    assert committed["item_id"] == "item_a" == speech_stopped["item_id"]

    asr = next(e for e in events if e["type"] == "transcript.item")
    assert asr["item_id"] == "item_a" == committed["item_id"]

    created = next(e for e in events if e.get("event") == "response.created")
    done = next(e for e in events if e.get("event") == "response.done")
    assistant_delta = next(e for e in events if e["type"] == "assistant.text.delta")
    assert done["response_id"] == "resp_x" == created["response_id"]
    assert assistant_delta["response_id"] == "resp_x"

    assert payload["transcript"] == [
        {"speaker": "candidate", "text": "我用 ROS2 做了机械臂运动控制。", "turn_id": "item_a", "source": "provider_asr"},
        {"speaker": "assistant", "text": "请说说你在插值算法上的取舍。", "turn_id": "resp_x", "source": "provider"},
    ]
    assert payload["audio_metrics"]["input_chunks"] == 0
    assert payload["audio_metrics"]["output_chunks"] == 0

    forbidden = {"data", "session", "instructions", "audio", "payload", "delta", "response"}
    for event in events:
        assert not (set(event) & forbidden), event
