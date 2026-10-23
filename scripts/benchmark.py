"""Asynchronous HTTP benchmark. Real latency only; errors are never counted as success."""

import argparse
import asyncio
import json
import os
import statistics
from time import perf_counter

import httpx


def summarize(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)

    def percentile(p: float) -> float:
        index = (len(ordered) - 1) * p
        lower = int(index)
        upper = min(lower + 1, len(ordered) - 1)
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)

    return {
        "min": ordered[0],
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "p90": percentile(0.90),
        "p95": percentile(0.95),
        "p99": percentile(0.99),
    }


async def run(args: argparse.Namespace) -> dict:
    semaphore = asyncio.Semaphore(args.concurrency)
    key = os.environ.get("LOCAL_API_KEY", "local")
    async with httpx.AsyncClient(
        timeout=args.timeout, headers={"Authorization": f"Bearer {key}"}
    ) as client:

        async def request(index: int) -> dict:
            async with semaphore:
                started = perf_counter()
                ttfc = queue_wait = None
                body = {
                    "model": "deepseek-ui",
                    "messages": [{"role": "user", "content": args.prompt}],
                    "stream": args.stream,
                }
                if args.conversations:
                    body["conversation_id"] = f"benchmark-{index % args.concurrency}"
                try:
                    if args.stream:
                        finished, content = False, False
                        async with client.stream(
                            "POST", args.url.rstrip("/") + "/v1/chat/completions", json=body
                        ) as response:
                            response.raise_for_status()
                            if "x-queue-wait-ms" in response.headers:
                                queue_wait = float(response.headers["x-queue-wait-ms"])
                            async for line in response.aiter_lines():
                                if not line.startswith("data: "):
                                    continue
                                if line == "data: [DONE]":
                                    finished = True
                                    break
                                event = json.loads(line[6:])
                                if "error" in event:
                                    raise RuntimeError(event["error"]["type"])
                                if event["choices"][0].get("delta", {}).get("content"):
                                    content = True
                                    if ttfc is None:
                                        ttfc = (perf_counter() - started) * 1000
                            if not finished or not content:
                                raise RuntimeError("incomplete_stream")
                    else:
                        response = await client.post(
                            args.url.rstrip("/") + "/v1/chat/completions", json=body
                        )
                        response.raise_for_status()
                        if not response.json()["choices"][0]["message"]["content"]:
                            raise RuntimeError("empty_response")
                    return {
                        "ok": True,
                        "total_ms": (perf_counter() - started) * 1000,
                        "ttfc_ms": ttfc,
                        "queue_wait_ms": queue_wait,
                    }
                except Exception as exc:
                    return {"ok": False, "error": type(exc).__name__}

        wall_started = perf_counter()
        results = await asyncio.gather(*(request(i) for i in range(args.requests)))
        elapsed = perf_counter() - wall_started
    successes = [r for r in results if r["ok"]]
    return {
        "requests": len(results),
        "successful": len(successes),
        "failed": len(results) - len(successes),
        "wall_seconds": elapsed,
        "successful_requests_per_second": len(successes) / elapsed,
        "latencies_ms": {
            name: summarize([r[name] for r in successes if r[name] is not None])
            for name in ["total_ms", "ttfc_ms", "queue_wait_ms"]
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--prompt", default="Reply only with PONG")
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--conversations", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1 or args.timeout <= 0:
        parser.error("requests, concurrency and timeout must be positive")
    result = asyncio.run(run(args))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"Requests: {result['requests']}  Successful: {result['successful']}  "
            f"Failed: {result['failed']}"
        )
        print(
            f"Measured throughput: {result['successful_requests_per_second']:.3f} "
            "successful requests/s"
        )
        print(
            f"{'Metric (ms)':<18}"
            + "".join(f"{name:>11}" for name in ["min", "mean", "median", "p90", "p95", "p99"])
        )
        for name, summary in result["latencies_ms"].items():
            print(
                f"{name:<18}"
                + (
                    "".join(f"{value:>11.2f}" for value in summary.values())
                    if summary
                    else " unavailable"
                )
            )
    if result["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
