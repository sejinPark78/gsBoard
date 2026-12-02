from core.models import Menu, Content
from core.theme import get_available_themes, render_themed_template
import hashlib
import re
import secrets
import smtplib
from datetime import datetime
from email.message import EmailMessage
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_async_db, async_engine
from core.models import Config, Board, BoardGroup, Menu, Content, Member, BoardNew, Popular, get_dynamic_write_model

router = APIRouter(tags=["admin"])
templates = Jinja2Templates(directory="templates")

ADMIN_LEVEL = 7

LEVEL_NAMES = {
    1: "Lv.1 손님(비회원)",
    2: "Lv.2 일반회원",
    3: "Lv.3 정회원(성도)",
    4: "Lv.4 세례교인/봉사자",
    5: "Lv.5 직분자/구역장",
    6: "Lv.6 교역자/목사",
    7: "Lv.7 최고관리자",
}

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def clamp_level(val, default: int = 1) -> int:
    try:
        v = int(val)
        return max(1, min(ADMIN_LEVEL, v))
    except (ValueError, TypeError):
        return default


def send_verification_email_task(to_email: str, mb_nick: str, verify_url: str):
    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        print(f"📧 [이메일 인증 링크 발급] 수신자: {to_email} | 인증 URL: {verify_url}")
        return

    msg = EmailMessage()
    msg["Subject"] = f"[{settings.APP_NAME}] 회원가입 이메일 인증을 완료해 주세요"
    msg["From"] = settings.SMTP_USER
    msg["To"] = to_email
    msg.set_content(f"안녕하세요 {mb_nick}님,\n아래 링크를 클릭하여 이메일 인증을 완료해 주세요:\n{verify_url}")
    msg.add_alternative(
        f"""
        <div style="font-family: sans-serif; max-width: 500px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 16px;">
            <h2 style="color: #4f46e5;">{settings.APP_NAME} 이메일 본인 인증</h2>
            <p>안녕하세요 <strong>{mb_nick}</strong>님! 가입을 완료하려면 아래 확인 버튼을 눌러주세요.</p>
            <div style="margin: 28px 0;">
                <a href="{verify_url}" style="background: #4f46e5; color: white; padding: 12px 24px; text-decoration: none; border-radius: 10px; font-weight: bold;">
                    ✅ 이메일 인증 확인 및 가입 완료
                </a>
            </div>
            <p style="font-size: 12px; color: #64748b;">버튼이 작동하지 않으면 아래 주소를 브라우저에 복사해 붙여넣으세요:<br>{verify_url}</p>
        </div>
        """,
        subtype="html",
    )
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
            print(f"✅ [이메일 인증 발송 완료] 수신자: {to_email}")
    except Exception as e:
        print(f"⚠️ 이메일 발송 실패: {e}")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, verified: int = 0):
    msg = "✅ 이메일 인증이 완료되었습니다! 이제 로그인하실 수 있습니다." if verified else None
    return render_themed_template(
        request,
        "login.html",
        context={"title": "로그인 - GS-Board", "error": None, "success": msg},
    )


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    mb_id: str = Form(...),
    mb_password: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    clean_mb_id = mb_id.strip()
    clean_mb_pw = mb_password.strip()
    print(f"🔑 [LOGIN TRY] mb_id={clean_mb_id!r}, pw_len={len(clean_mb_pw)}")
    member = await db.scalar(select(Member).where(Member.mb_id == clean_mb_id))
    if not member or member.mb_password != hash_pw(clean_mb_pw):
        print(f"❌ [LOGIN FAIL] found={bool(member)}, db_pw={getattr(member, 'mb_password', None)}, input_hash={hash_pw(clean_mb_pw)}")
        return render_themed_template(
            request,
            "login.html",
            context={"title": "로그인 - GS-Board", "error": "아이디 또는 비밀번호가 일치하지 않습니다.", "success": None},
        )

    eff_level = min(ADMIN_LEVEL, max(1, member.mb_level or 2))
    if eff_level < ADMIN_LEVEL and (eff_level <= 1 or (member.mb_email_certify2 and not member.mb_email_certify)):
        return render_themed_template(
            request,
            "login.html",
            context={
                "title": "로그인 - GS-Board",
                "error": f"아직 이메일 인증이 완료되지 않았습니다. ({member.mb_email} 메일함을 확인해 주세요)",
                "success": None,
            },
        )

    request.session["mb_id"] = member.mb_id
    request.session["mb_nick"] = member.mb_nick
    request.session["mb_level"] = eff_level
    return RedirectResponse(url="/" if eff_level < ADMIN_LEVEL else "/admin", status_code=303)


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return render_themed_template(
        request,
        "register.html",
        context={"title": "회원가입 - GS-Board", "error": None, "verify_preview_url": None},
    )


@router.post("/register", response_class=HTMLResponse)
async def register_submit(
    request: Request,
    background_tasks: BackgroundTasks,
    mb_id: str = Form(...),
    mb_password: str = Form(...),
    mb_nick: str = Form(...),
    mb_email: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    clean_id = "".join(c for c in mb_id.lower() if c.isalnum() or c == "_")
    if len(clean_id) < 3:
        return render_themed_template(
            request,
            "register.html",
            context={"title": "회원가입 - GS-Board", "error": "아이디는 영문/숫자 3자 이상이어야 합니다.", "verify_preview_url": None},
        )

    clean_email = mb_email.strip().lower()
    if not EMAIL_REGEX.match(clean_email):
        return render_themed_template(
            request,
            "register.html",
            context={
                "title": "회원가입 - GS-Board",
                "error": "유효하지 않은 이메일 형식입니다. (예: user@example.com 형태로 정확히 입력해 주세요)",
                "verify_preview_url": None,
            },
        )

    id_exists = await db.scalar(select(Member).where(Member.mb_id == clean_id))
    if id_exists:
        return render_themed_template(
            request,
            "register.html",
            context={"title": "회원가입 - GS-Board", "error": "이미 사용 중인 아이디입니다.", "verify_preview_url": None},
        )

    email_exists = await db.scalar(select(Member).where(Member.mb_email == clean_email))
    if email_exists:
        return render_themed_template(
            request,
            "register.html",
            context={"title": "회원가입 - GS-Board", "error": "이미 가입된 이메일 주소입니다.", "verify_preview_url": None},
        )

    token = secrets.token_urlsafe(24)
    new_member = Member(
        mb_id=clean_id,
        mb_password=hash_pw(mb_password),
        mb_name=mb_nick,
        mb_nick=mb_nick,
        mb_email=clean_email,
        mb_level=1,
        mb_point=1000,
        mb_email_certify=None,
        mb_email_certify2=token,
        mb_ip=request.client.host if request.client else "127.0.0.1",
    )
    db.add(new_member)
    await db.commit()

    base_url = str(request.base_url).rstrip("/")
    verify_url = f"{base_url}/verify-email?mb_id={clean_id}&token={token}"

    background_tasks.add_task(send_verification_email_task, clean_email, mb_nick, verify_url)

    return render_themed_template(
        request,
        "register.html",
        context={
            "title": "이메일 인증 대기 - GS-Board",
            "error": None,
            "registered_email": clean_email,
            "verify_preview_url": None,
            "smtp_configured": bool(settings.SMTP_USER and settings.SMTP_PASSWORD),
        },
    )


@router.get("/verify-email")
async def verify_email(
    request: Request,
    mb_id: str,
    token: str,
    db: AsyncSession = Depends(get_async_db),
):
    member = await db.scalar(select(Member).where(Member.mb_id == mb_id))
    if not member or member.mb_email_certify2 != token:
        return render_themed_template(
            request,
            "login.html",
            context={"title": "인증 실패 - GS-Board", "error": "유효하지 않거나 이미 만료된 인증 링크입니다.", "success": None},
        )

    member.mb_email_certify = datetime.now()
    member.mb_email_certify2 = ""
    if (member.mb_level or 1) < 2:
        member.mb_level = 2
    await db.commit()

    request.session["mb_id"] = member.mb_id
    request.session["mb_nick"] = member.mb_nick
    request.session["mb_level"] = min(ADMIN_LEVEL, max(1, member.mb_level or 2))
    return RedirectResponse(url="/", status_code=303)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)


@router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    saved: int = 0,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    config = await db.scalar(select(Config).limit(1))
    boards = (await db.scalars(select(Board).order_by(Board.bo_order.asc(), Board.bo_table.asc()))).all()
    groups = (await db.scalars(select(BoardGroup).order_by(BoardGroup.gr_order.asc(), BoardGroup.gr_id.asc()))).all()
    members = (await db.scalars(select(Member).order_by(Member.mb_level.desc(), Member.mb_no.desc()).limit(100))).all()
    member_count = await db.scalar(select(func.count()).select_from(Member))
    new_post_count = await db.scalar(select(func.count()).select_from(BoardNew))
    popular_words = (await db.scalars(select(Popular).order_by(Popular.pp_id.desc()).limit(20))).all()

    return render_themed_template(
        request,
        "admin_dashboard.html",
        context={
            "title": "관리자 대시보드 - GS-Board",
            "config": config,
            "boards": boards,
            "groups": groups,
            "members": members,
            "level_names": LEVEL_NAMES,
            "member_count": member_count,
            "new_post_count": new_post_count,
            "popular_words": popular_words,
            "menus": (await db.scalars(select(Menu).order_by(func.left(Menu.me_code, 2).asc(), func.length(Menu.me_code).asc(), Menu.me_order.asc(), Menu.me_id.asc()))).all(),
            "contents": (await db.scalars(select(Content).order_by(Content.co_id.asc()))).all(),
            "banners": __import__("json").loads(getattr(config, "cf_main_banners", None) or "[]"),
            "available_themes": get_available_themes(),
            "available_themes": get_available_themes(),
            "saved": saved,
        },
    )


@router.post("/admin/boards/bulk-update")
async def admin_bulk_update_boards(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """그누보드6 스타일 게시판 설정 + 출력순서 + 7단계 권한(목록/읽기/쓰기/댓글) 일괄 저장"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    form = await request.form()
    boards = (await db.scalars(select(Board))).all()

    for b in boards:
        t = b.bo_table
        if f"bo_subject_{t}" in form:
            b.bo_subject = str(form.get(f"bo_subject_{t}")).strip()
        if f"gr_id_{t}" in form:
            b.gr_id = str(form.get(f"gr_id_{t}")).strip()
        if f"bo_skin_{t}" in form:
            b.bo_skin = str(form.get(f"bo_skin_{t}")).strip()
            b.bo_mobile_skin = b.bo_skin
        if f"bo_order_{t}" in form:
            try:
                b.bo_order = int(form.get(f"bo_order_{t}", 0))
            except ValueError:
                b.bo_order = 0
        if f"bo_list_level_{t}" in form:
            b.bo_list_level = clamp_level(form.get(f"bo_list_level_{t}"), 1)
        if f"bo_read_level_{t}" in form:
            b.bo_read_level = clamp_level(form.get(f"bo_read_level_{t}"), 1)
        if f"bo_write_level_{t}" in form:
            b.bo_write_level = clamp_level(form.get(f"bo_write_level_{t}"), 2)
        if f"bo_comment_level_{t}" in form:
            b.bo_comment_level = clamp_level(form.get(f"bo_comment_level_{t}"), 2)

        b.bo_use_search = 1 if form.get(f"bo_use_search_{t}") == "1" else 0

    await db.commit()
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@router.post("/admin/members/bulk-update")
async def admin_bulk_update_members(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """회원 등급(1~7단계), 닉네임, 포인트, 이메일 인증 상태 일괄 저장"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    form = await request.form()
    members = (await db.scalars(select(Member))).all()

    for m in members:
        no = m.mb_no
        if f"mb_nick_{no}" in form:
            m.mb_nick = str(form.get(f"mb_nick_{no}")).strip()
        if f"mb_level_{no}" in form:
            m.mb_level = clamp_level(form.get(f"mb_level_{no}"), 2)
        if f"mb_point_{no}" in form:
            try:
                m.mb_point = int(form.get(f"mb_point_{no}", 0))
            except ValueError:
                pass
        if form.get(f"mb_certify_{no}") == "1":
            if not m.mb_email_certify:
                m.mb_email_certify = datetime.now()
            m.mb_email_certify2 = ""

    await db.commit()
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@router.post("/admin/members/{mb_no}/delete")
async def admin_delete_member(
    mb_no: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    target = await db.scalar(select(Member).where(Member.mb_no == mb_no))
    if target and target.mb_id != request.session.get("mb_id"):
        from sqlalchemy import text
        target_id = target.mb_id
        for tbl in ("gs_point", "gs_board_new", "gs_scrap", "gs_memo", "gs_login"):
            try:
                await db.execute(text(f"DELETE FROM {tbl} WHERE mb_id = :mb_id"), {"mb_id": target_id})
            except Exception:
                pass
        await db.execute(delete(Member).where(Member.mb_no == mb_no))
        os.makedirs("data/favicon", exist_ok=True)
        if reset_favicon == "1":
            config.cf_favicon = ""
        elif favicon_file and getattr(favicon_file, "filename", ""):
            ext = os.path.splitext(favicon_file.filename)[1].lower()
            if ext in {".png", ".ico", ".jpg", ".jpeg", ".webp", ".svg"}:
                fname = f"favicon_{int(time.time())}{ext}"
                with open(os.path.join("data/favicon", fname), "wb") as out_f:
                    out_f.write(await favicon_file.read())
                config.cf_favicon = f"/data/favicon/{fname}"

        await db.commit()

    return RedirectResponse(url="/admin?saved=1", status_code=303)


@router.post("/admin/config/update")
async def admin_update_config(
    request: Request,
    cf_title: str = Form(...),
    cf_theme: str = Form(default="gs-modern"),
    cf_intercept_ip: str = Form(default=""),
    logo_light_file: UploadFile = File(default=None),
    logo_dark_file: UploadFile = File(default=None),
    reset_logo_light: str = Form(default=""),
    reset_logo_dark: str = Form(default=""),
    favicon_file: UploadFile = File(default=None),
    reset_favicon: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    import os, time
    os.makedirs("data/logo", exist_ok=True)
    config = await db.scalar(select(Config).limit(1))
    if config:
        config.cf_title = cf_title.strip()
        config.cf_theme = cf_theme.strip()
        config.cf_intercept_ip = cf_intercept_ip.strip()

        if reset_logo_light == "1":
            config.cf_logo_light = ""
        elif logo_light_file and getattr(logo_light_file, "filename", ""):
            ext = os.path.splitext(logo_light_file.filename)[1].lower()
            if ext in {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}:
                fname = f"logo_light_{int(time.time())}{ext}"
                with open(os.path.join("data/logo", fname), "wb") as out_f:
                    out_f.write(await logo_light_file.read())
                config.cf_logo_light = f"/data/logo/{fname}"

        if reset_logo_dark == "1":
            config.cf_logo_dark = ""
        elif logo_dark_file and getattr(logo_dark_file, "filename", ""):
            ext = os.path.splitext(logo_dark_file.filename)[1].lower()
            if ext in {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}:
                fname = f"logo_dark_{int(time.time())}{ext}"
                with open(os.path.join("data/logo", fname), "wb") as out_f:
                    out_f.write(await logo_dark_file.read())
                config.cf_logo_dark = f"/data/logo/{fname}"

        await db.commit()
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@router.post("/admin/board/create")
async def admin_create_board(
    request: Request,
    bo_table: str = Form(...),
    bo_subject: str = Form(...),
    bo_order: int = Form(default=12),
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    clean_table = "".join(c for c in bo_table.lower() if c.isalnum() or c == "_")
    exists = await db.scalar(select(Board).where(Board.bo_table == clean_table))
    if not exists and clean_table:
        db.add(
            Board(
                bo_table=clean_table,
                gr_id="community",
                bo_subject=bo_subject,
                bo_order=bo_order,
                bo_list_level=1,
                bo_read_level=1,
                bo_write_level=2,
                bo_comment_level=2,
            )
        )
        await db.commit()

        WriteModel = get_dynamic_write_model(clean_table)
        async with async_engine.begin() as conn:
            await conn.run_sync(WriteModel.__table__.create, checkfirst=True)

    return RedirectResponse(url="/admin?saved=1", status_code=303)


@router.post("/admin/popular/{pp_id}/delete")
async def admin_delete_popular(
    pp_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    await db.execute(delete(Popular).where(Popular.pp_id == pp_id))
    await db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/popular/clear")
async def admin_clear_popular(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    await db.execute(delete(Popular))
    await db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/menus/bulk-update")
async def admin_menus_bulk_update(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """그누보드6 스타일 메뉴설정(이름, 링크, 새창, 순서, PC/모바일 사용) 일괄 저장"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    form = await request.form()
    menus = (await db.scalars(select(Menu))).all()
    for m in menus:
        mid = m.me_id
        if f"me_name_{mid}" in form:
            m.me_name = str(form.get(f"me_name_{mid}")).strip()
        if f"me_link_{mid}" in form:
            m.me_link = str(form.get(f"me_link_{mid}")).strip()
        if f"me_target_{mid}" in form:
            m.me_target = str(form.get(f"me_target_{mid}")).strip()
        if f"me_order_{mid}" in form:
            try:
                m.me_order = int(form.get(f"me_order_{mid}", 0))
            except ValueError:
                m.me_order = 0
        if f"me_use_{mid}" in form:
            m.me_use = int(form.get(f"me_use_{mid}", 1))
            m.me_mobile_use = m.me_use
    await db.commit()
    return RedirectResponse(url="/admin?saved=1#menu-section", status_code=303)


@router.post("/admin/menus/create")
async def admin_menu_create(
    request: Request,
    parent_code: str = Form(default=""),
    me_name: str = Form(...),
    me_link: str = Form(default="#"),
    me_order: int = Form(default=1),
    db: AsyncSession = Depends(get_async_db),
):
    """1차 대메뉴(2자리 코드) 또는 2차 하위메뉴(4자리 코드) 생성"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    all_codes = (await db.scalars(select(Menu.me_code))).all()
    if not parent_code:
        # 1차 대메뉴 생성 (10, 20, 30...)
        top_nums = [int(c) for c in all_codes if len(c) == 2 and c.isdigit()]
        next_num = (max(top_nums) + 10) if top_nums else 10
        new_code = f"{next_num:02d}"
    else:
        # 선택한 1차 메뉴 아래 2차 하위메뉴 생성 (1010, 1020...)
        sub_nums = [int(c[2:]) for c in all_codes if len(c) == 4 and c.startswith(parent_code) and c[2:].isdigit()]
        next_sub = (max(sub_nums) + 10) if sub_nums else 10
        new_code = f"{parent_code}{next_sub:02d}"

    db.add(Menu(me_code=new_code, me_name=me_name.strip(), me_link=me_link.strip() or "#", me_target="self", me_order=me_order, me_use=1, me_mobile_use=1))
    await db.commit()
    return RedirectResponse(url="/admin?saved=1#menu-section", status_code=303)


@router.post("/admin/menus/{me_id}/delete")
async def admin_menu_delete(
    me_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    target = await db.scalar(select(Menu).where(Menu.me_id == me_id))
    if target:
        if len(target.me_code) == 2:
            await db.execute(delete(Menu).where(Menu.me_code.like(f"{target.me_code}%")))
        else:
            await db.execute(delete(Menu).where(Menu.me_id == me_id))
        await db.commit()
    return RedirectResponse(url="/admin?saved=1#menu-section", status_code=303)


@router.post("/admin/contents/create")
async def admin_content_create(
    request: Request,
    co_id: str = Form(...),
    co_subject: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    """새 정적 페이지(gs_content) 생성 후 편집 화면으로 이동"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    clean_id = "".join(c for c in co_id.lower() if c.isalnum() or c == "_")[:20]
    exists = await db.scalar(select(Content).where(Content.co_id == clean_id))
    if not exists and clean_id:
        db.add(Content(co_id=clean_id, co_subject=co_subject.strip(), co_content=f"<h2>{co_subject.strip()}</h2><p>내용을 입력해 주세요.</p>", co_html=1))
        await db.commit()
        return RedirectResponse(url=f"/content/{clean_id}?edit=1", status_code=303)
    return RedirectResponse(url="/admin?saved=1#content-section", status_code=303)


@router.post("/admin/contents/{co_id}/delete")
async def admin_content_delete(
    co_id: str,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    await db.execute(delete(Content).where(Content.co_id == co_id))
    await db.commit()
    return RedirectResponse(url="/admin?saved=1#content-section", status_code=303)


@router.post("/admin/banners/add")
async def admin_banner_add(
    request: Request,
    banner_title: str = Form(default=""),
    banner_subtitle: str = Form(default=""),
    banner_link: str = Form(default=""),
    banner_file: UploadFile = File(...),
    db: AsyncSession = Depends(get_async_db),
):
    """메인 히어로 슬라이드 배너 이미지 등록 (WebP 자동 최적화 변환)"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    import os, time, json
    from PIL import Image
    import io

    os.makedirs("data/banner", exist_ok=True)
    config = await db.scalar(select(Config).limit(1))
    if config and banner_file and getattr(banner_file, "filename", ""):
        raw_bytes = await banner_file.read()
        fname = f"banner_{int(time.time() * 1000)}.webp"
        fpath = os.path.join("data/banner", fname)
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGBA")
            else:
                img = img.convert("RGB")
            # 최대 가로 1600px 리사이징 후 고화질 WebP 저장
            if img.width > 1600:
                ratio = 1600 / float(img.width)
                img = img.resize((1600, int(img.height * ratio)), Image.Resampling.LANCZOS)
            img.save(fpath, "WEBP", quality=88, method=4)
        except Exception:
            ext = os.path.splitext(banner_file.filename)[1].lower() or ".jpg"
            fname = f"banner_{int(time.time() * 1000)}{ext}"
            fpath = os.path.join("data/banner", fname)
            with open(fpath, "wb") as out_f:
                out_f.write(raw_bytes)

        banners = json.loads(getattr(config, "cf_main_banners", None) or "[]")
        banners.append({
            "id": str(int(time.time() * 1000)),
            "image": f"/data/banner/{fname}",
            "title": banner_title.strip(),
            "subtitle": banner_subtitle.strip(),
            "link": banner_link.strip(),
        })
        config.cf_main_banners = json.dumps(banners, ensure_ascii=False)
        await db.commit()
    return RedirectResponse(url="/admin?saved=1#banner-section", status_code=303)


@router.post("/admin/banners/{banner_id}/delete")
async def admin_banner_delete(
    banner_id: str,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    import os, json
    config = await db.scalar(select(Config).limit(1))
    if config:
        banners = json.loads(getattr(config, "cf_main_banners", None) or "[]")
        new_banners = []
        for b in banners:
            if str(b.get("id")) == str(banner_id):
                img_path = b.get("image", "").lstrip("/")
                if img_path and os.path.exists(img_path):
                    try:
                        os.remove(img_path)
                    except OSError:
                        pass
            else:
                new_banners.append(b)
        config.cf_main_banners = json.dumps(new_banners, ensure_ascii=False)
        await db.commit()
    return RedirectResponse(url="/admin?saved=1#banner-section", status_code=303)


@router.get("/admin/visits", response_class=HTMLResponse)
async def admin_visit_list(
    request: Request,
    fr_date: str = "",
    to_date: str = "",
    q: str = "",
    tab: str = "list",
    page: int = 1,
    db: AsyncSession = Depends(get_async_db),
):
    """그누보드6 스타일 상세 접속자 집계 (IP, 접속경로, 브라우저, OS, 기기, 기간검색 및 원클릭 IP 차단)"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)

    from sqlalchemy import text
    from core.visit import parse_user_agent

    config = await db.scalar(select(Config).limit(1))
    blocked_raw = (config.cf_intercept_ip if config and config.cf_intercept_ip else "")
    blocked_ips = {line.strip() for line in blocked_raw.splitlines() if line.strip()}

    where_clauses = ["1=1"]
    params = {}
    if fr_date:
        where_clauses.append("vi_date >= :fr_date")
        params["fr_date"] = fr_date
    if to_date:
        where_clauses.append("vi_date <= :to_date")
        params["to_date"] = to_date
    if q.strip():
        where_clauses.append("(vi_ip LIKE :q OR vi_referer LIKE :q OR vi_agent LIKE :q)")
        params["q"] = f"%{q.strip()}%"

    where_sql = " AND ".join(where_clauses)
    total_count = (await db.execute(text(f"SELECT COUNT(*) FROM gs_visit WHERE {where_sql}"), params)).scalar() or 0

    per_page = 25
    page = max(1, page)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    offset = (page - 1) * per_page

    rows = (
        await db.execute(
            text(
                f"SELECT vi_id, vi_ip, vi_date, vi_time, vi_referer, vi_agent, vi_browser, vi_os, vi_device "
                f"FROM gs_visit WHERE {where_sql} ORDER BY vi_id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": per_page, "offset": offset},
        )
    ).mappings().all()

    visits = []
    for r in rows:
        item = dict(r)
        if not item.get("vi_browser") or not item.get("vi_os"):
            br, os_name, dev = parse_user_agent(item.get("vi_agent", ""))
            item["vi_browser"] = item.get("vi_browser") or br
            item["vi_os"] = item.get("vi_os") or os_name
            item["vi_device"] = item.get("vi_device") or dev
        item["is_blocked"] = item["vi_ip"] in blocked_ips
        visits.append(item)

    # 통계 탭(브라우저/OS/기기/시간대 요약) 데이터 집계
    stat_rows = []
    if tab in ("browser", "os", "device", "hour"):
        col_map = {
            "browser": "COALESCE(NULLIF(vi_browser, ''), 'Other')",
            "os": "COALESCE(NULLIF(vi_os, ''), 'Other')",
            "device": "COALESCE(NULLIF(vi_device, ''), 'unknown')",
            "hour": "LEFT(CAST(vi_time AS CHAR), 2)",
        }
        col_expr = col_map[tab]
        s_res = (
            await db.execute(
                text(f"SELECT {col_expr} AS label, COUNT(*) AS cnt FROM gs_visit WHERE {where_sql} GROUP BY label ORDER BY cnt DESC LIMIT 30"),
                params,
            )
        ).mappings().all()
        stat_rows = [dict(s) for s in s_res]

    return render_themed_template(
        request,
        "admin_visits.html",
        {
            "title": "접속자 집계 - GS-Board 관리자",
            "config": config,
            "visits": visits,
            "total_count": total_count,
            "page": page,
            "total_pages": total_pages,
            "fr_date": fr_date,
            "to_date": to_date,
            "q": q,
            "tab": tab,
            "stat_rows": stat_rows,
            "blocked_ips": sorted(blocked_ips),
        },
    )


@router.post("/admin/visits/block-ip")
async def admin_visit_block_ip(
    request: Request,
    ip: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    """접속자 목록에서 의심스러운 IP를 원클릭으로 즉시 차단(cf_intercept_ip 등록)"""
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    target_ip = ip.strip()
    config = await db.scalar(select(Config).limit(1))
    if config and target_ip:
        lines = [line.strip() for line in (config.cf_intercept_ip or "").splitlines() if line.strip()]
        if target_ip not in lines:
            lines.append(target_ip)
            config.cf_intercept_ip = "\n".join(lines)
            await db.commit()
    return RedirectResponse(url="/admin/visits?blocked=1", status_code=303)


@router.post("/admin/visits/unblock-ip")
async def admin_visit_unblock_ip(
    request: Request,
    ip: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < ADMIN_LEVEL:
        return RedirectResponse(url="/login", status_code=303)
    target_ip = ip.strip()
    config = await db.scalar(select(Config).limit(1))
    if config and target_ip:
        lines = [line.strip() for line in (config.cf_intercept_ip or "").splitlines() if line.strip() and line.strip() != target_ip]
        config.cf_intercept_ip = "\n".join(lines)
        await db.commit()
    return RedirectResponse(url="/admin/visits?unblocked=1", status_code=303)
