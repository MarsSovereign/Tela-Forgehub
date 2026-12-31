"""Routes for the queue, what follows it, and comparing results."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException

from .after_queue import DELAYS, AfterQueue
from .engines.comfy_import import NotAWorkflow, parse_workflow
from .jobs import JobQueue
from .media_tools import MediaError, compare_command, run_ffmpeg


def add_queue_routes(app: FastAPI, queue: JobQueue, after: AfterQueue, left, *, models, media, ffmpeg) -> None:
    @app.get("/api/queue")
    def queue_state():
        return {**queue.state(), "shutdown": after.state(), "delays": DELAYS, "left": left.public()}

    @app.post("/api/queue")
    def queue_action(body: dict):
        """{pause: bool} | {order: [ids]} | {clear: "waiting" | "finished"} | {group: true} | {retry: true}: all that failed"""
        if "pause" in body:
            queue.pause(bool(body["pause"]))
        if isinstance(body.get("order"), list):
            queue.reorder([str(x) for x in body["order"]])
        if body.get("group"):
            queue.group()
        if body.get("retry"):
            queue.retry_failed()
        if body.get("clear") == "waiting":
            queue.cancel_waiting()
        elif body.get("clear") == "finished":
            queue.forget_finished()
        return queue.state()

    @app.post("/api/queue/left")
    def left_over(body: dict):
        """{go}: what the last run of the program did not finish. True: the requests to send again; false: forgets them."""
        got = left.take()
        queue._keep()
        queue.broadcast({"type": "left", "left": []})
        return got if body.get("go") else []

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str):
        job = queue.retry(job_id)
        if job is None:
            raise HTTPException(404, "this job cannot be repeated")
        return job.public()

    @app.post("/api/queue/shutdown")
    def arm_shutdown(body: dict):
        return after.arm(bool(body.get("on")), body.get("delay"))

    @app.post("/api/notify/test")
    def notify_test():
        return after.test()

    @app.post("/api/compare")
    def compare(body: dict):
        """{a, b, layout: side | stack, dst}: before and after in one file."""
        a, b, dst = (str(body.get(k, "")) for k in ("a", "b", "dst"))
        ia, ib = media(a), media(b)
        if not ia.get("exists") or not ib.get("exists") or not dst:
            raise HTTPException(404, "file not found")
        try:
            run_ffmpeg(compare_command(ffmpeg(), a, b, dst, info_a=ia, info_b=ib, layout=str(body.get("layout", "side"))), dst)
        except MediaError as e:
            raise HTTPException(400, str(e)) from None
        return {"path": dst}

    @app.post("/api/workflow/parse")
    def parse(body: dict):
        try:
            return parse_workflow(str(body.get("text", "")), models())
        except NotAWorkflow as e:
            raise HTTPException(400, f"not a ComfyUI workflow: {e}") from None
