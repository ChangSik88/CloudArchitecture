"""부하 생성과 ECS 작업 수 관찰 도구 (표준 라이브러리만 사용, Colab 노트북에서 exec로 불러온다)."""

import json
import random
import threading
import time
import urllib.error
import urllib.request


def one(base, svc, question, timeout=60):
    """chat 요청 1건. 상태 코드와 걸린 시간(ms)을 돌려준다. 연결 실패는 status 0."""
    t0 = time.time()
    req = urllib.request.Request(
        f"{base}/api/{svc}/chat", data=json.dumps({"question": question}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    status, no_ev = 0, None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status = r.status
            no_ev = json.loads(r.read()).get("noEvidence")
    except urllib.error.HTTPError as e:
        status = e.code
    except Exception:
        status = 0
    return {"t": t0, "svc": svc, "status": status, "ms": int((time.time() - t0) * 1000), "noEvidence": no_ev}


def start(base, svc, questions, workers, seconds, pause=0.0, out=None):
    """workers개 스레드가 seconds초 동안 질문을 계속 보낸다. (스레드 목록, 결과 목록)을 바로 돌려준다."""
    out = out if out is not None else []
    end = time.time() + seconds

    def work():
        while time.time() < end:
            out.append(one(base, svc, random.choice(questions)))
            if pause:
                time.sleep(pause)

    threads = [threading.Thread(target=work, daemon=True) for _ in range(workers)]
    for t in threads:
        t.start()
    return threads, out


def watch(ecs, cluster, services, seconds, every=20, out=None):
    """서비스별 desired/running 작업 수를 every초마다 기록한다. services는 {이름: ECS 서비스명}."""
    out = out if out is not None else []
    end = time.time() + seconds

    def work():
        while time.time() < end:
            res = ecs.describe_services(cluster=cluster, services=list(services.values()))["services"]
            by_name = {s["serviceName"]: s for s in res}
            for label, name in services.items():
                s = by_name[name]
                out.append({"t": time.time(), "svc": label, "desired": s["desiredCount"], "running": s["runningCount"]})
            time.sleep(every)

    th = threading.Thread(target=work, daemon=True)
    th.start()
    return th, out


def _pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p / 100))] if values else 0


def summarize(records):
    """서비스별 요청 수, 성공, 상태 코드 분포, 응답 시간(p50, p95, 최대)을 표로 출력한다."""
    print(f"{'svc':8} {'n':>5} {'ok':>5} {'rate/s':>7} {'p50ms':>7} {'p95ms':>7} {'maxms':>7}  status")
    for svc in sorted({r["svc"] for r in records}):
        rs = [r for r in records if r["svc"] == svc]
        span = max(max(r["t"] + r["ms"] / 1000 for r in rs) - min(r["t"] for r in rs), 1)
        codes = {}
        for r in rs:
            codes[r["status"]] = codes.get(r["status"], 0) + 1
        ms = [r["ms"] for r in rs if r["status"] == 200]
        print(f"{svc:8} {len(rs):>5} {codes.get(200, 0):>5} {len(rs) / span:>7.1f} "
              f"{_pct(ms, 50):>7} {_pct(ms, 95):>7} {max(ms, default=0):>7}  {codes}")


def timeline(tasks, probes, t_start, step=30):
    """step초 구간마다 서비스별 작업 수(desired/running)와 프로브 결과(성공/전체, p95)를 나란히 출력한다."""
    last = max(r["t"] for r in tasks + probes) if (tasks or probes) else t_start
    print(f"{'sec':>5} | " + " | ".join(f"{s:^30}" for s in sorted({r['svc'] for r in tasks})))
    sec = 0
    while t_start + sec <= last:
        lo, hi = t_start + sec, t_start + sec + step
        cells = []
        for svc in sorted({r["svc"] for r in tasks}):
            tk = [r for r in tasks if r["svc"] == svc and lo <= r["t"] < hi]
            pr = [r for r in probes if r["svc"] == svc and lo <= r["t"] < hi]
            ok = sum(1 for r in pr if r["status"] == 200)
            p95 = _pct([r["ms"] for r in pr if r["status"] == 200], 95)
            t_txt = f"task {tk[-1]['running']}/{tk[-1]['desired']}" if tk else "task -"
            cells.append(f"{t_txt:12} ok {ok}/{len(pr)} p95 {p95}ms".ljust(30))
        print(f"{sec:>5} | " + " | ".join(cells))
        sec += step
