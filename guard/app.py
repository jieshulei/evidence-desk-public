"""Local-only review service. Uploads stay in process. Only reviewed text reaches SQLite."""

import re, base64, csv, io, json, os, sqlite3, threading, time, uuid, hashlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Literal
from fastapi import FastAPI, UploadFile, HTTPException, Response, Request
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from guard.audit import ROOT, CORPUS, Library, models, field
from guard.scan import pages, lines

app = FastAPI(title="SpecGuard", version="1.0")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
POOL = ThreadPoolExecutor(max_workers=1)
LOCK = threading.RLock()
JOBS = {}
DB = ROOT / ".runtime" / "reviews.db"
HYBRID = os.getenv("SPECGUARD_HYBRID") == "1"
LIMIT = 12 * 1024 * 1024
LABEL = {
    "match": "一致",
    "conflict": "冲突",
    "unknown": "待核实",
    "edit": "需修改",
    "accept": "保留",
    "pending": "待补证",
    "": "未复核",
}


@app.middleware("http")
async def local(request: Request, call_next):
    if request.method != "GET":
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return Response(status_code=403)
        if (
            not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > LIMIT + 4096
        ):
            return Response(status_code=413)
    res = await call_next(request)
    res.headers["Cache-Control"] = "no-store"
    return res


def db():
    DB.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS reviews (job TEXT, idx INTEGER, body TEXT, PRIMARY KEY(job,idx))"
    )
    return conn


def get(key):
    job = JOBS.get(key)
    if not job:
        raise HTTPException(404, "任务已过期，请重新导入。")
    return job


def ready(key):
    job = get(key)
    if job["state"] != "done":
        raise HTTPException(409, "尚未完成")
    if hashlib.sha256(CORPUS.read_bytes()).hexdigest() != job["revision"]:
        raise HTTPException(409, "资料已更新，请重新导入并核查。")
    return job


def aggregate(parts):
    return next(
        v
        for v in ("conflict", "unknown", "match")
        if any(p["verdict"] == v for p in parts)
    )


def item(lib, source, model, page):
    parts = lib.check(source["text"], model, HYBRID)
    return dict(
        **source,
        page=page,
        model=model,
        parts=parts,
        verdict=aggregate(parts),
        decision="",
        memo="",
        revision=0,
    )


def process(key, blob, text):
    job = get(key)
    try:
        lib = Library()
        job.update(progress="识别文字与版面", revision=lib.revision)
        scanned = []
        assets = []
        if text:
            scanned.append(
                [
                    dict(text=t.strip(), box=None, confidence=None)
                    for t in text.splitlines()
                    if t.strip()
                ]
            )
        else:
            for i, image in enumerate(pages(blob)):
                job.update(progress=f"正在识别第 {i + 1} 页")
                buff = io.BytesIO()
                image.save(buff, format="JPEG", quality=90)
                assets.append(
                    "data:image/jpeg;base64,"
                    + base64.b64encode(buff.getvalue()).decode()
                )
                scanned.append(lines(image))
        rows = []
        ignored = []
        for page, entries in enumerate(scanned):
            ids = set().union(*(models(e["text"]) for e in entries))
            fallback = next(iter(ids)) if len(ids) == 1 else ""
            for entry in entries:
                q = entry["text"]
                if not text and not (
                    field(q)
                    or re.search(r"\d\s*(?:[Kk]|分钟|年|[mM][bB]|万|小时|倍|%|像素)", q)
                ):
                    ignored.append(dict(**entry, page=page, model=fallback))
                    continue
                if len(rows) >= 40 or len(q) > 500:
                    raise ValueError("每批最多 40 条，每条不超过 500 字。")
                job.update(progress=f"检索手册并核对第 {len(rows) + 1} 条")
                rows.append(item(lib, entry, fallback, page))
        if not rows and not ignored:
            raise ValueError("没有识别到文字，请更换清晰图片或粘贴文案。")
        with LOCK:
            job.update(
                state="done",
                version=0,
                progress="核对完成",
                assets=assets,
                items=rows,
                ignored=ignored,
                remote=bool(os.getenv("EVIDENCE_LLM_BASE_URL")),
                model=os.getenv("EVIDENCE_LLM_MODEL", "lab4-qwen2.5-1.5b:latest"),
            )
    except Exception as e:
        msg = (
            str(e)
            if isinstance(e, ValueError)
            and any("\u4e00" <= c <= "\u9fff" for c in str(e))
            else "解析失败，请检查文件格式、密码或本地识别环境。"
        )
        job.update(state="error", progress=msg)


def submit(name, blob=None, text=None):
    key = uuid.uuid4().hex
    with LOCK:
        for k, v in list(JOBS.items()):
            if v["state"] != "working" and time.time() - v["created"] > 7200:
                JOBS.pop(k)
        if sum(v["state"] == "working" for v in JOBS.values()) >= 3:
            raise HTTPException(429, "任务较多，请稍后重试。")
        if len(JOBS) >= 16:
            oldest = next(k for k, v in JOBS.items() if v["state"] != "working")
            JOBS.pop(oldest)
        JOBS[key] = dict(
            id=key,
            name=name[:150],
            state="working",
            created=time.time(),
            progress="等待识别",
        )
    POOL.submit(process, key, blob, text)
    return {"id": key}


class Copy(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class Change(BaseModel):
    revision: int
    decision: Literal["accept", "edit", "pending", ""] = ""
    memo: str = Field(default="", max_length=500)


@app.post("/api/upload")
async def upload(file: UploadFile):
    blob = await file.read(LIMIT + 1)
    if len(blob) > LIMIT:
        raise HTTPException(413, "文件不能超过 12 MB")
    return submit(file.filename or "上传文件", blob)


@app.post("/api/text")
def prose(body: Copy):
    if not body.text.strip():
        raise HTTPException(422, "请填写文案")
    return submit("粘贴文案", text=body.text)


@app.get("/api/jobs/{key}")
def poll(key: str):
    with LOCK:
        job = get(key)
        return snapshot(ready(key)) if job["state"] == "done" else job.copy()


def check_view(job, version):
    if version is not None and version != job["version"]:
        raise HTTPException(409, "列表已变化，请重新载入任务后再操作。")


def snapshot(job):
    # Items are replaced, never mutated. Serialize a consistent list outside LOCK.
    return {**job, "items": job["items"][:], "ignored": job["ignored"][:]}


def find(job, idx):
    if not 0 <= idx < len(job["items"]):
        raise HTTPException(404, "未找到该条")
    return job["items"][idx]


@app.put("/api/jobs/{key}/{idx:int}")
def save(key: str, idx: int, change: Change, version: int | None = None):
    with LOCK:
        job = ready(key)
        check_view(job, version)
        row = find(job, idx)
        if row["revision"] != change.revision:
            raise HTTPException(409, "复核已经变化，请重新加载。")
        revised = {**row, **change.model_dump(), "revision": change.revision + 1}
        with closing(db()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO reviews VALUES(?,?,?)",
                (
                    key,
                    idx,
                    json.dumps(
                        {
                            "data": revised,
                            "source": job["revision"],
                            "name": job["name"],
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
        job["items"][idx] = revised
        job["version"] += 1
        return revised


@app.post("/api/jobs/{key}/{idx}/recheck")
def recheck(
    key: str,
    idx: int,
    body: Copy,
    ignored: bool = False,
    revision: int = 0,
    version: int | None = None,
):
    q = body.text.strip()
    if not q or len(q) > 500:
        raise HTTPException(422, "单条文案须为 1 至 500 字")
    with LOCK:
        job = ready(key)
        if ignored and version is None:
            raise HTTPException(409, "补核需要列表版本，请重新载入任务。")
        check_view(job, version)
        if ignored and not 0 <= idx < len(job["ignored"]):
            raise HTTPException(404)
        old = job["ignored"][idx] if ignored else find(job, idx)
    revised = item(
        Library(),
        dict(text=q, box=old["box"], confidence=old["confidence"]),
        old["model"],
        old["page"],
    )
    with LOCK:
        job = ready(key)
        check_view(job, version)
        if ignored:
            if (
                len(job["items"]) >= 40
                or idx >= len(job["ignored"])
                or job["ignored"][idx] is not old
            ):
                raise HTTPException(409)
            revised["original"] = old["text"]
            job["ignored"].pop(idx)
            job["items"].append(revised)
        else:
            if find(job, idx)["revision"] != revision:
                raise HTTPException(409, "请刷新后重试")
            revised.update(
                original=old.get("original", old["text"]), revision=revision + 1
            )
            with closing(db()) as conn, conn:
                conn.execute("DELETE FROM reviews WHERE job=? AND idx=?", (key, idx))
            job["items"][idx] = revised
        job["version"] += 1
        return snapshot(job)


@app.post("/api/jobs/{key}/{idx}/suggest")
def suggest(key: str, idx: int, revision: int | None = None):
    with LOCK:
        row = find(ready(key), idx)
        if revision is not None and row["revision"] != revision:
            raise HTTPException(409, "文案已变化，请重新载入任务。")
    try:
        result = [Library().suggest(p) for p in row["parts"]]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(422, "模型不可用或引文未通过校验，保留原判定。")
    with LOCK:
        if find(ready(key), idx) is not row:
            raise HTTPException(409, "文案已变化，请重试")
    return result


def clean(value):
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


@app.get("/api/jobs/{key}/export.csv")
def export(key: str, version: int | None = None):
    with LOCK:
        job = ready(key)
        check_view(job, version)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "物料",
                "页码",
                "原始识别",
                "待核文案",
                "机型",
                "拆分事实",
                "系统判断",
                "说明",
                "引文",
                "官方来源",
                "段落",
                "字符区间",
                "手册版本",
                "资料指纹",
                "人工复核",
                "备注",
            ]
        )
        for row in job["items"]:
            for p in row["parts"]:
                r = p["evidence"] or {}
                writer.writerow(
                    map(
                        clean,
                        [
                            job["name"],
                            row["page"] + 1,
                            row.get("original", row["text"]),
                            row["text"],
                            p["model"],
                            p["claim"],
                            LABEL[p["verdict"]],
                            p["note"],
                            r.get("text", ""),
                            r.get("source_url", ""),
                            r.get("paragraph", ""),
                            f"{r['start']}–{r['end']}" if r else "",
                            r.get("version", ""),
                            job["revision"],
                            LABEL[row["decision"]],
                            row["memo"],
                        ],
                    )
                )
        return Response(
            "\ufeff" + buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="review.csv"'},
        )


if (ROOT / "studio/dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "studio/dist", html=True))
