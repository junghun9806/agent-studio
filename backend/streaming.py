"""Read an authenticated local Gateway stream. Never retry an incomplete model turn."""
from .i18n import tr, korean
from http.client import HTTPConnection, HTTPException
import json
import socket
import threading
import time

from .openclaw_cli import RuntimeErrorResponse as Problem, redact, skill_claims, turn_result

MAX_BYTES = 4 * 1024 * 1024


def _events(response):
    lines = []
    size = 0
    while True:
        line = response.readline(MAX_BYTES + 1)
        if not line:
            raise Problem(tr("Gateway stream closed before completion.", "Gateway 스트림이 완료 전에 닫혔습니다."))
        size += len(line)
        if size > MAX_BYTES:
            raise Problem(tr("Gateway stream exceeded its size limit.", "Gateway 스트림 크기 제한을 넘었습니다."))
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            lines.append(line[5:].lstrip())
        elif not line and lines:
            data = b"\n".join(lines)
            lines.clear()
            if data == b"[DONE]":
                return
            yield json.loads(data)


def stream_turn(folder, agent, message, session, cancel, publish, timeout=330):
    config = json.loads((folder / "openclaw.json").read_bytes())
    gateway = config["gateway"]
    if not gateway.get("http", {}).get("endpoints", {}).get("chatCompletions", {}).get("enabled"):
        raise Problem(tr("Redeploy with the new settings to use streaming.", "스트리밍을 사용하려면 새 설정으로 재배포하세요."), 409)
    if agent not in config["agents"]["entries"] or gateway["bind"] != "loopback":
        raise Problem(tr("Check the local Gateway and deployed agents.", "로컬 Gateway와 배포된 에이전트를 확인하세요."))
    if cancel():
        raise Problem(tr("Run stopped", "실행 중지"), 409)
    # No proxy, redirects or user-supplied host. Bind the request to the worker-selected session.
    conn = HTTPConnection("127.0.0.1", gateway["port"], timeout=timeout)
    finished = threading.Event()
    deadline = time.monotonic() + timeout
    watcher = None
    try:
        conn.request("POST", "/v1/chat/completions", headers={
            "Authorization": "Bearer " + gateway["auth"]["token"],
            "Content-Type": "application/json", "Accept": "text/event-stream"
        }, body=json.dumps({"model": "openclaw/" + agent, "user": session,
                            "messages": [{"role": "user", "content": message}],
                            "stream": True, "stream_options": {"include_usage": True}}).encode())
        transport = conn.sock

        def interrupt():
            while not finished.wait(.2):
                if cancel() or time.monotonic() >= deadline:
                    try:
                        transport.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    break

        watcher = threading.Thread(target=interrupt, daemon=True)
        watcher.start()
        output, usage, last = "", {}, 0
        claims = []
        with conn.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() != "text/event-stream":
                raise Problem((f"Gateway 스트리밍 요청 실패 (HTTP {response.status})" if korean() else f"Gateway streaming request failed (HTTP {response.status})"))
            for event in _events(response):
                if cancel():
                    raise Problem(tr("Run stopped", "실행 중지"), 409)
                if event.get("error"):
                    raise Problem(tr("Gateway reported a generation failure.", "Gateway가 응답 생성 실패를 보고했습니다."))
                claims.extend(skill_claims(event.get("meta")))
                counts = event.get("usage") or {}
                for src, dst in (("prompt_tokens", "input"), ("completion_tokens", "output"), ("total_tokens", "total")):
                    if type(counts.get(src)) is int:
                        usage[dst] = counts[src]
                for choice in event.get("choices", []):
                    if choice.get("finish_reason") not in (None, "stop"):
                        raise Problem(tr("The model response ended unexpectedly.", "모델 응답이 비정상 종료되었습니다."))
                    piece = (choice.get("delta") or {}).get("content")
                    if isinstance(piece, str) and piece:
                        output += piece
                        if time.monotonic() - last >= .3:
                            # Withhold an unfinished word so a credential split over chunks
                            # cannot be published before the redactor recognizes it.
                            safe = redact(output, folder)
                            if safe and not safe[-1].isspace():
                                safe = safe[:-len(safe.rsplit(None, 1)[-1])]
                            if safe.strip():
                                publish(safe)
                            last = time.monotonic()
        if not output.strip():
            raise Problem(tr("The agent returned no text.", "에이전트가 텍스트 응답을 반환하지 않았습니다."))
        return turn_result(folder, agent, session, output.strip(), usage, claims)
    except (OSError, HTTPException, ValueError, TypeError, AttributeError, IndexError):
        raise Problem(tr("Failed to receive Gateway stream", "Gateway 스트림 수신 실패")) from None
    finally:
        finished.set()
        conn.close()
        if watcher:
            watcher.join(timeout=1)
