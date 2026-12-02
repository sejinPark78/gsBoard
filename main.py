from api.mypage import router as mypage_router
from api.pastoral import router as pastoral_router
from core.visit import track_and_get_visit_stats
from core.models import Menu, Content
from core.theme import render_themed_template
import os
import re
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from core.config import settings
from core.database import async_engine, AsyncSessionLocal, get_async_db, Base
from core.models import Config, Member, BoardGroup, Board, BoardFile, Popular, get_dynamic_write_model
from api.board import router as board_router, extract_thumbnail_from_post
from api.admin import router as admin_router, hash_pw

redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
templates = Jinja2Templates(directory="templates")


def is_ip_blocked(client_ip: str, intercept_rules: str) -> bool:
    if not client_ip or not intercept_rules:
        return False
    for line in intercept_rules.splitlines():
        rule = line.strip()
        if not rule:
            continue
        pattern = "^" + re.escape(rule).replace(r"\+", "[0-9]+") + "$"
        if re.match(pattern, client_ip):
            return True
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"🚀 [{settings.APP_NAME}] Starting on Python {sys.version}")
    
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async with AsyncSessionLocal() as session:
        # DB에 등록된 모든 기존 게시판(비봉중앙교회 게시판 포함) 동적 모델 활성화
        existing_boards = (await session.scalars(select(Board.bo_table))).all()
        for bo_table in existing_boards:
            wm = get_dynamic_write_model(bo_table)
            async with async_engine.begin() as conn:
                await conn.run_sync(wm.__table__.create, checkfirst=True)

        # 테스트 편의를 위해 admin 계정이 있으면 비밀번호를 1234로 보장(또는 생성)
        admin_member = await session.scalar(select(Member).where(Member.mb_id == "admin"))
        if not admin_member:
            session.add(Member(
                mb_id="admin",
                mb_password=hash_pw("1234"),
                mb_name="세진",
                mb_nick="최고관리자",
                mb_level=10,
                mb_point=10000,
            ))
        else:
            admin_member.mb_password = hash_pw("1234")
            admin_member.mb_level = 10

        await session.commit()
        
    yield
    await async_engine.dispose()
    await redis_client.aclose()

app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def ip_intercept_middleware(request: Request, call_next):
    client_ip = request.client.host if request.client else ""
    if not request.url.path.startswith(("/static", "/data")):
        async with AsyncSessionLocal() as session:
            cfg = await session.scalar(select(Config).limit(1))
            if cfg and cfg.cf_intercept_ip and client_ip and is_ip_blocked(client_ip, cfg.cf_intercept_ip):
                return PlainTextResponse("접근이 차단된 IP입니다. (Blocked by GS-Board Security)", status_code=403)
            request.state.site_title = cfg.cf_title if (cfg and cfg.cf_title) else "비봉중앙교회"
            request.state.logo_light = getattr(cfg, "cf_logo_light", "") or ""
            request.state.logo_dark = getattr(cfg, "cf_logo_dark", "") or ""
            raw_favicon = (getattr(cfg, "cf_favicon", "") or "").strip()
            request.state.favicon = raw_favicon or "/data/favicon/favicon.png"
            # 로그인된 회원의 최신 등급(mb_level) 및 닉네임을 DB에서 실시간 동기화 (재로그인 불필요)
            sess_mb_id = request.session.get("mb_id")
            if sess_mb_id:
                cur_mem = await session.scalar(select(Member).where(Member.mb_id == sess_mb_id))
                if cur_mem:
                    request.session["mb_level"] = min(7, max(1, int(cur_mem.mb_level or 2)))
                    request.session["mb_nick"] = cur_mem.mb_nick

            request.state.active_theme = cfg.cf_theme if (cfg and cfg.cf_theme) else "gs-modern"
            request.state.active_theme = cfg.cf_theme if (cfg and cfg.cf_theme) else "gs-modern"

            groups = (await session.scalars(select(BoardGroup).order_by(BoardGroup.gr_order.asc(), BoardGroup.gr_id.asc()))).all()
            boards = (await session.scalars(select(Board).order_by(Board.bo_order.asc(), Board.bo_table.asc()))).all()
            nav_groups = []
            for g in groups:
                g_boards = [b for b in boards if b.gr_id == g.gr_id]
                if g_boards:
                    nav_groups.append({"gr_id": g.gr_id, "gr_subject": g.gr_subject, "boards": g_boards})
            grouped_ids = {g.gr_id for g in groups}
            other_boards = [b for b in boards if b.gr_id not in grouped_ids]
            if other_boards:
                nav_groups.append({"gr_id": "etc", "gr_subject": "기타게시판", "boards": other_boards})
            request.state.nav_groups = nav_groups

            # gs_menu 테이블에서 1차(2자리 코드)/2차(4자리 코드) 계층형 메뉴 트리 로드
            all_menus = (await session.scalars(select(Menu).where(Menu.me_use == 1).order_by(Menu.me_order.asc(), Menu.me_code.asc()))).all()
            top_menus = [m for m in all_menus if len(m.me_code) == 2]
            nav_menus = []
            for tm in top_menus:
                subs = [sm for sm in all_menus if len(sm.me_code) == 4 and sm.me_code.startswith(tm.me_code)]
                nav_menus.append({"me_id": tm.me_id, "me_code": tm.me_code, "me_name": tm.me_name, "me_link": tm.me_link, "me_target": tm.me_target, "children": subs})
            request.state.nav_menus = nav_menus
            request.state.visit_stats = await track_and_get_visit_stats(request, session)
    return await call_next(request)


app.add_middleware(SessionMiddleware, secret_key="gs-board-super-secret-key")

os.makedirs("data/file", exist_ok=True)
os.makedirs("static", exist_ok=True)
app.mount("/data", StaticFiles(directory="data"), name="data")
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(board_router)
app.include_router(admin_router)
app.include_router(pastoral_router)
app.include_router(mypage_router)


@app.get("/", response_class=HTMLResponse)
async def portal_home(request: Request, db: AsyncSession = Depends(get_async_db)):
    config = await db.scalar(select(Config).limit(1))
    boards = (await db.scalars(select(Board).order_by(Board.bo_order.asc(), Board.bo_table.asc()))).all()

    board_widgets = []
    gallery_posts = []

    for b in boards:
        WriteModel = get_dynamic_write_model(b.bo_table)
        try:
            posts = (await db.scalars(
                select(WriteModel)
                .where(WriteModel.wr_is_comment == 0)
                .order_by(WriteModel.wr_id.desc())
                .limit(5)
            )).all()
        except Exception:
            continue

        # 각 게시글의 썸네일(기존 첨부파일 또는 유튜브 썸네일) 자동 감지
        for p in posts:
            if not p.wr_1:
                bf = await db.scalar(
                    select(BoardFile.bf_file).where(
                        BoardFile.bo_table == b.bo_table,
                        BoardFile.wr_id == p.wr_id,
                        BoardFile.bf_file != "",
                    ).order_by(BoardFile.bf_no.asc()).limit(1)
                )
                if bf and not bf.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                    bf = None
                p.wr_1 = f"/data/file/{b.bo_table}/{bf}" if bf else extract_thumbnail_from_post(p)
            gallery_posts.append({"bo_table": b.bo_table, "bo_subject": b.bo_subject, "post": p})

        board_widgets.append({"board": b, "posts": posts})

    # 전체 게시판의 최신글을 작성일시(wr_datetime) 기준 최신순으로 정렬 (이미지가 있는 최신글 우선, 그 다음 일반 최신글)
    from datetime import datetime
    gallery_posts.sort(
        key=lambda x: (
            1 if getattr(x["post"], "wr_1", "") else 0,
            getattr(x["post"], "wr_datetime", None) or datetime.min,
            getattr(x["post"], "wr_id", 0),
        ),
        reverse=True,
    )

    pop_stmt = (
        select(Popular.pp_word, func.count(Popular.pp_id).label("cnt"))
        .group_by(Popular.pp_word)
        .order_by(func.count(Popular.pp_id).desc())
        .limit(7)
    )
    popular_keywords = [row[0] for row in (await db.execute(pop_stmt)).all()]

    return render_themed_template(
        request,
        "index.html",
        context={
            "config": config,
            "board_widgets": board_widgets,
            "gallery_posts": gallery_posts[:4],
            "popular_keywords": popular_keywords,
            "banners": __import__("json").loads(getattr(config, "cf_main_banners", None) or "[]"),
            "title": f"{config.cf_title if config else 'GS-Board'} - 포털 홈",
        },
    )


@app.get("/api/status")
async def system_status(db: AsyncSession = Depends(get_async_db)):
    result = await db.execute(text("SELECT VERSION()"))
    mysql_version = result.scalar()
    await redis_client.set("gs_status", "Pure Async Active!")
    redis_status = await redis_client.get("gs_status")

    return {
        "project": settings.APP_NAME,
        "python_version": sys.version.split()[0],
        "mysql_version": mysql_version,
        "redis_status": redis_status,
    }


@app.get("/search", response_class=HTMLResponse)
async def global_search(
    request: Request,
    q: str = "",
    bo_table: str = "",
    db: AsyncSession = Depends(get_async_db),
):
    """전체 게시판 비동기 통합 검색 (검색 허용 + 권한 충족 게시판 대상)"""
    from sqlalchemy import or_
    from api.board import is_valid_search_word, is_image_path

    config = await db.scalar(select(Config).limit(1))
    clean_q = q.strip()
    user_level = min(7, max(1, int(request.session.get("mb_level", 1) or 1)))

    # 검색 허용(bo_use_search=1) 및 목록 접근 권한(bo_list_level) 충족 게시판 조회
    stmt = (
        select(Board)
        .where(Board.bo_use_search == 1, Board.bo_list_level <= user_level)
        .order_by(Board.bo_order.asc(), Board.bo_table.asc())
    )
    searchable_boards = (await db.scalars(stmt)).all()

    search_results = []
    total_hits = 0

    if clean_q:
        if is_valid_search_word(clean_q):
            client_ip = request.client.host if request.client else "127.0.0.1"
            db.add(Popular(pp_word=clean_q, pp_ip=client_ip))
            await db.commit()

        for b in searchable_boards:
            if bo_table and b.bo_table != bo_table:
                continue
            WriteModel = get_dynamic_write_model(b.bo_table)
            try:
                filter_cond = or_(
                    WriteModel.wr_subject.contains(clean_q),
                    WriteModel.wr_content.contains(clean_q),
                    WriteModel.wr_name.contains(clean_q),
                )
                cnt = await db.scalar(
                    select(func.count()).select_from(WriteModel).where(WriteModel.wr_is_comment == 0, filter_cond)
                ) or 0
                if cnt == 0:
                    continue

                posts = (await db.scalars(
                    select(WriteModel)
                    .where(WriteModel.wr_is_comment == 0, filter_cond)
                    .order_by(WriteModel.wr_id.desc())
                    .limit(10 if not bo_table else 30)
                )).all()

                # 첨부파일 및 썸네일 매핑
                for p in posts:
                    bfiles = (await db.scalars(
                        select(BoardFile).where(
                            BoardFile.bo_table == b.bo_table,
                            BoardFile.wr_id == p.wr_id,
                            BoardFile.bf_file != "",
                        ).order_by(BoardFile.bf_no.asc())
                    )).all()
                    p.attached_files = [bf.bf_source or bf.bf_file for bf in bfiles]
                    if not is_image_path(getattr(p, "wr_1", "")):
                        p.wr_1 = ""
                    if not p.wr_1:
                        for bf in bfiles:
                            if is_image_path(bf.bf_file):
                                clean_f = bf.bf_file.lstrip("/")
                                p.wr_1 = f"/{clean_f}" if clean_f.startswith("data/file/") else f"/data/file/{b.bo_table}/{clean_f}"
                                break
                        if not p.wr_1:
                            p.wr_1 = extract_thumbnail_from_post(p)

                total_hits += cnt
                search_results.append({"board": b, "count": cnt, "posts": posts})
            except Exception:
                continue

    pop_stmt = (
        select(Popular.pp_word, func.count(Popular.pp_id).label("cnt"))
        .group_by(Popular.pp_word)
        .order_by(func.count(Popular.pp_id).desc())
        .limit(7)
    )
    popular_keywords = [row[0] for row in (await db.execute(pop_stmt)).all()]

    return render_themed_template(
        request,
        "search.html",
        context={
            "config": config,
            "q": clean_q,
            "selected_bo_table": bo_table,
            "search_results": search_results,
            "total_hits": total_hits,
            "popular_keywords": popular_keywords,
            "title": f"'{clean_q}' 통합검색 결과 - {config.cf_title if config else 'GS-Board'}" if clean_q else "통합검색 - GS-Board",
        },
    )


@app.get("/bbs/content/{co_id}")
async def legacy_content_redirect(co_id: str):
    """기존 그누보드6 주소(/bbs/content/...) 접속 시 /content/... 로 자동 연결"""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=f"/content/{co_id}", status_code=301)


@app.get("/content/{co_id}", response_class=HTMLResponse)
async def view_static_content(
    request: Request,
    co_id: str,
    edit: int = 0,
    db: AsyncSession = Depends(get_async_db),
):
    """정적 페이지(교회소개, 인사말, 예배안내, 찾아오시는 길 등) 렌더링"""
    from fastapi import HTTPException
    content = await db.scalar(select(Content).where(Content.co_id == co_id))
    if not content:
        raise HTTPException(status_code=404, detail="존재하지 않는 페이지입니다.")
    content.co_hit = (content.co_hit or 0) + 1
    await db.commit()
    return render_themed_template(
        request,
        "content_view.html",
        {
            "title": f"{content.co_subject} - {getattr(request.state, 'site_title', 'GS-Board')}",
            "content": content,
            "edit_mode": bool(edit),
        },
    )


@app.post("/content/{co_id}/edit")
async def edit_static_content(
    request: Request,
    co_id: str,
    db: AsyncSession = Depends(get_async_db),
):
    from fastapi.responses import RedirectResponse
    if request.session.get("mb_level", 1) < 7:
        return RedirectResponse(url="/login", status_code=303)
    form = await request.form()
    content = await db.scalar(select(Content).where(Content.co_id == co_id))
    if content:
        content.co_subject = str(form.get("co_subject", content.co_subject)).strip()
        content.co_content = str(form.get("co_content", content.co_content))
        await db.commit()
    return RedirectResponse(url=f"/content/{co_id}", status_code=303)
