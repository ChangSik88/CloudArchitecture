"""검색 -> 근거 판정 -> 답변 생성.

근거 부족은 두 단계로 판정한다.
1. 검색 최고 점수가 MIN_SCORE 미만이면 모델을 부르지 않는다.
2. 점수는 넘었지만 검색된 문서에 답이 없으면 모델이 NO_EVIDENCE만 출력한다.
"""

import os
import re
import time

import boto3
from botocore.config import Config

KB_ID = os.environ.get("KB_ID", "")
MODEL_ID = os.environ.get("CHAT_MODEL_ID", "apac.amazon.nova-lite-v1:0")
MIN_SCORE = float(os.environ.get("MIN_SCORE", "0.4"))
TOP_K = 4

NAMES = {"food": "식품관", "fashion": "패션관"}
DOC_TYPES = {"policy": "규정", "faq": "FAQ", "law": "법령", "case": "상담 사례"}
NO_EVIDENCE = "NO_EVIDENCE"
NO_EVIDENCE_TEXT = (
    "확인 가능한 안내가 없습니다. 고객센터 1500-0000(평일 09:00~18:00)으로 문의해 주세요."
)

SYSTEM = """너는 가상 TV 홈쇼핑 데일리온 {name}의 고객센터 챗봇이다.
출력 형식 (반드시 지킨다):
- 첫 줄은 "판정: 있음" 또는 "판정: 없음" 중 하나만 쓴다.
- "판정: 있음"일 때만 둘째 줄부터 답변을 쓴다. "판정: 없음"이면 첫 줄만 쓴다.

판정 기준:
- 있음: [근거]에 질문과 같은 상황을 다루는 문장이 있다. 표현이 조금 달라도 같은 상황이면 있음이다.
  예: 질문 "택을 떼고 한 번 입어 봤는데 반품되나요?", 근거 "택을 떼었거나 훼손했다면 교환과 반품이 되지 않습니다" → 있음.
- 없음: 비슷한 다른 조항을 넓혀 적용하거나 유추해야만 답할 수 있다. 이때 "불가합니다"처럼 단정해서 답하지 않는다.
- 세트 상품의 구성품 중 일부(예: 4팩 중 한 팩, 세트 중 바지 한 벌)만 처리하려는 질문인데 [근거]에 세트 일부 처리 기준이 없으면 없음이다. 상품 전체에 대한 조항을 세트 일부에 그대로 적용하지 않는다.

답변 규칙:
1. [근거] 문서에 적힌 내용만으로 답한다. 일반 상식이나 다른 쇼핑몰 기준으로 추측하지 않는다.
2. 규정, FAQ, 법령이 상담 사례와 다르면 규정을 따른다.
3. 기한, 금액, 횟수는 근거에 적힌 그대로 쓴다.
4. 한국어 존댓말로 2~4문장 안에 답한다. 문서 번호나 파일명은 쓰지 않는다."""

_kb = None
_llm = None


def _clients():
    global _kb, _llm
    if _kb is None:
        # 기본 대기 시간(읽기 60초)이면 응답 없는 연결 하나가 ALB 60초 제한까지 요청을 붙잡아 504가 된다.
        # 평소 응답은 1~2초이므로 짧게 끊고 한 번 더 시도한다.
        # adaptive: 호출 제한(Throttling)을 받으면 이 작업의 호출 속도를 스스로 늦춘다.
        _kb = boto3.client("bedrock-agent-runtime", config=Config(
            connect_timeout=3, read_timeout=10, retries={"max_attempts": 3, "mode": "adaptive"}))
        _llm = boto3.client("bedrock-runtime", config=Config(
            connect_timeout=3, read_timeout=15, retries={"max_attempts": 3, "mode": "adaptive"}))
    return _kb, _llm


def retrieve(question: str) -> list[dict]:
    kb, _ = _clients()
    res = kb.retrieve(
        knowledgeBaseId=KB_ID,
        retrievalQuery={"text": question},
        retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": TOP_K}},
    )
    hits = []
    for r in res.get("retrievalResults", []):
        meta = r.get("metadata", {})
        uri = r.get("location", {}).get("s3Location", {}).get("uri", "")
        hits.append({
            "title": meta.get("title", uri.rsplit("/", 1)[-1]),
            "docType": meta.get("docType", "policy"),
            "updatedAt": meta.get("updatedAt", ""),
            "file": uri.split("/", 3)[-1] if uri else "",
            "score": round(float(r.get("score", 0)), 3),
            "text": r["content"]["text"],
        })
    return hits


def generate(service: str, question: str, hits: list[dict]) -> str:
    _, llm = _clients()
    context = "\n\n".join(
        f"[근거 {i + 1}] ({DOC_TYPES.get(h['docType'], h['docType'])}) {h['title']}\n{h['text']}"
        for i, h in enumerate(hits)
    )
    res = llm.converse(
        modelId=MODEL_ID,
        system=[{"text": SYSTEM.format(name=NAMES.get(service, service), no=NO_EVIDENCE)}],
        messages=[{"role": "user", "content": [{"text": f"{context}\n\n[질문]\n{question}"}]}],
        inferenceConfig={"maxTokens": 400, "temperature": 0},
    )
    return res["output"]["message"]["content"][0]["text"].strip()


def _staged(stage, fn, *args):
    # 어느 단계(검색, 생성)에서 실패했는지 오류에 표시해 로그로 남긴다
    try:
        return fn(*args)
    except Exception as e:
        e.stage = stage
        raise


def answer(service: str, question: str) -> dict:
    t0 = time.time()
    hits = _staged("retrieve", retrieve, question)
    t1 = time.time()
    timings = {"retrieveMs": int((t1 - t0) * 1000), "generateMs": 0}
    top = max((h["score"] for h in hits), default=0.0)
    if top < MIN_SCORE:
        return {**_no_evidence("low_score", top, hits), "timings": timings}
    raw = _staged("generate", generate, service, question, hits)
    timings["generateMs"] = int((time.time() - t1) * 1000)
    covered, text = parse_verdict(raw)
    if not covered:
        # 판정 원문 첫 줄을 남겨 오판(지나친 기권)을 추적한다
        return {**_no_evidence("model_abstained", top, hits), "timings": timings,
                "verdict": raw.strip().splitlines()[0][:80] if raw.strip() else ""}
    # 규정을 앞에 두어 출처 카드에서 규정이 먼저 보이게 한다
    hits.sort(key=lambda h: (h["docType"] == "case", -h["score"]))
    sources = [{**h, "text": h["text"][:300], "docTypeLabel": DOC_TYPES.get(h["docType"], h["docType"])}
               for h in hits[:3]]
    return {"answer": text, "noEvidence": False, "reason": "answered", "topScore": top,
            "sources": sources, "timings": timings}


_VERDICT = re.compile(r"^[\s*#>\[]*판정\s*[:：]?\s*[*\]]*\s*(있음|없음)[\s*\].,]*")


def parse_verdict(raw: str) -> tuple[bool, str]:
    """모델 출력의 판정을 읽는다. 판정이 없거나 '없음'이면 근거 없음으로 본다.

    모델이 '**판정: 있음**'처럼 꾸미거나 판정과 답을 한 줄에 붙여 써도 읽는다.
    """
    text = raw.strip()
    if not text or NO_EVIDENCE in text:
        return False, ""
    m = _VERDICT.match(text)
    if not m or m.group(1) != "있음":
        return False, ""
    body = text[m.end():].strip()
    return (True, body) if body else (False, "")


def _no_evidence(reason: str, top: float, hits: list[dict]) -> dict:
    # 근거가 없을 때는 출처를 보여주지 않는다. 점수는 기준값 조정용으로 남긴다.
    return {"answer": NO_EVIDENCE_TEXT, "noEvidence": True, "reason": reason, "topScore": top,
            "sources": [], "candidates": [{"file": h["file"], "score": h["score"]} for h in hits]}
