import hashlib
import re
import secrets
import smtplib
from datetime import datetime
from email.message import EmailMessage
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_async_db, async_engine
from core.models import Config, Board, BoardGroup, Member, BoardNew, Popular, get_dynamic_write_model

router = APIRouter(tags=["admin"])
templates = Jinja2Templates(directory="templates")

# 엄격한 영문/표준 이메일 정규식 (adc@닷컴 같은 비표준 도메인 원천 차단)
EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def send_verification_email_task(to_email: str, mb_nick: str, verify_url: str):
    """백그라운드에서 실제 인증 이메일을 발송합니다 (SMTP 설정 시 작동)."""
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
    except Exception as e:
        print(f"⚠️ 이메일 발송 실패: {e}")


# 1. 로그인 화면 및 처리 (이메일 미인증 계정 차단 포함)
@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, verified: int = 0):
    msg = "✅ 이메일 인증이 완료되었습니다! 이제 로그인하실 수 있습니다." if verified else None
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"title": "로그인 - GS-Board", "error": None, "success": msg},
    )


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    mb_id: str = Form(...),
    mb_password: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    member = await db.scalar(select(Member).where(Member.mb_id == mb_id))
    if not member or member.mb_password != hash_pw(mb_password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"title": "로그인 - GS-Board", "error": "아이디 또는 비밀번호가 일치하지 않습니다.", "success": None},
        )

    # 최고관리자(레벨 10)가 아닌데 이메일 인증 토큰(mb_email_certify2)이 남아있고 인증일시(mb_email_certify)가 없으면 차단
    if member.mb_level < 10 and member.mb_email_certify2 and not member.mb_email_certify:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "title": "로그인 - GS-Board",
                "error": f"아직 이메일 인증이 완료되지 않았습니다. ({member.mb_email} 메일함을 확인해 주세요)",
                "success": None,
            },
        )

    request.session["mb_id"] = member.mb_id
    request.session["mb_nick"] = member.mb_nick
    request.session["mb_level"] = member.mb_level
    return RedirectResponse(url="/" if member.mb_level < 10 else "/admin", status_code=303)


# 2. 비동기 회원가입 화면 및 이메일 검증/인증토큰 발급
@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="register.html",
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
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"title": "회원가입 - GS-Board", "error": "아이디는 영문/숫자 3자 이상이어야 합니다.", "verify_preview_url": None},
        )

    # 이메일 정규식 검증 (adc@닷컴 등 차단)
    clean_email = mb_email.strip().lower()
    if not EMAIL_REGEX.match(clean_email):
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "title": "회원가입 - GS-Board",
                "error": "유효하지 않은 이메일 형식입니다. (예: user@example.com 형태로 정확히 입력해 주세요)",
                "verify_preview_url": None,
            },
        )

    # 아이디 및 이메일 중복 검사
    id_exists = await db.scalar(select(Member).where(Member.mb_id == clean_id))
    if id_exists:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"title": "회원가입 - GS-Board", "error": "이미 사용 중인 아이디입니다.", "verify_preview_url": None},
        )

    email_exists = await db.scalar(select(Member).where(Member.mb_email == clean_email))
    if email_exists:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"title": "회원가입 - GS-Board", "error": "이미 가입된 이메일 주소입니다.", "verify_preview_url": None},
        )

    # 보안 인증 토큰 발급
    token = secrets.token_urlsafe(24)
    new_member = Member(
        mb_id=clean_id,
        mb_password=hash_pw(mb_password),
        mb_name=mb_nick,
        mb_nick=mb_nick,
        mb_email=clean_email,
        mb_level=2,
        mb_point=1000,
        mb_email_certify=None,       # 아직 미인증 상태
        mb_email_certify2=token,     # 인증 토큰 저장
        mb_ip=request.client.host if request.client else "127.0.0.1",
    )
    db.add(new_member)
    await db.commit()

    base_url = str(request.base_url).rstrip("/")
    verify_url = f"{base_url}/verify-email?mb_id={clean_id}&token={token}"

    # FastAPI 비동기 백그라운드 큐로 인증 메일 발송
    background_tasks.add_task(send_verification_email_task, clean_email, mb_nick, verify_url)

    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "title": "이메일 인증 대기 - GS-Board",
            "error": None,
            "registered_email": clean_email,
            "verify_preview_url": verify_url,
            "smtp_configured": bool(settings.SMTP_USER and settings.SMTP_PASSWORD),
        },
    )


# 3. 이메일 인증 링크 클릭 시 계정 활성화 처리
@router.get("/verify-email")
async def verify_email(
    request: Request,
    mb_id: str,
    token: str,
    db: AsyncSession = Depends(get_async_db),
):
    member = await db.scalar(select(Member).where(Member.mb_id == mb_id))
    if not member or member.mb_email_certify2 != token:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"title": "인증 실패 - GS-Board", "error": "유효하지 않거나 이미 만료된 인증 링크입니다.", "success": None},
        )

    # 인증 완료 기록 및 토큰 비우기
    member.mb_email_certify = datetime.now()
    member.mb_email_certify2 = ""
    await db.commit()

    # 인증 완료 즉시 자동 로그인시켜 홈으로 이동
    request.session["mb_id"] = member.mb_id
    request.session["mb_nick"] = member.mb_nick
    request.session["mb_level"] = member.mb_level
    return RedirectResponse(url="/", status_code=303)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)


@router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < 10:
        return RedirectResponse(url="/login", status_code=303)

    config = await db.scalar(select(Config).limit(1))
    boards = (await db.scalars(select(Board).order_by(Board.bo_table.asc()))).all()
    member_count = await db.scalar(select(func.count()).select_from(Member))
    new_post_count = await db.scalar(select(func.count()).select_from(BoardNew))
    popular_words = (await db.scalars(select(Popular).order_by(Popular.pp_id.desc()).limit(20))).all()

    return templates.TemplateResponse(
        request=request,
        name="admin_dashboard.html",
        context={
            "title": "관리자 대시보드 - GS-Board",
            "config": config,
            "boards": boards,
            "member_count": member_count,
            "new_post_count": new_post_count,
            "popular_words": popular_words,
        },
    )


@router.post("/admin/config/update")
async def admin_update_config(
    request: Request,
    cf_title: str = Form(...),
    cf_intercept_ip: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < 10:
        return RedirectResponse(url="/login", status_code=303)

    config = await db.scalar(select(Config).limit(1))
    if config:
        config.cf_title = cf_title.strip()
        config.cf_intercept_ip = cf_intercept_ip.strip()
        await db.commit()

    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/board/create")
async def admin_create_board(
    request: Request,
    bo_table: str = Form(...),
    bo_subject: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < 10:
        return RedirectResponse(url="/login", status_code=303)

    clean_table = "".join(c for c in bo_table.lower() if c.isalnum() or c == "_")
    exists = await db.scalar(select(Board).where(Board.bo_table == clean_table))
    if not exists and clean_table:
        db.add(Board(bo_table=clean_table, gr_id="community", bo_subject=bo_subject))
        await db.commit()

        WriteModel = get_dynamic_write_model(clean_table)
        async with async_engine.begin() as conn:
            await conn.run_sync(WriteModel.__table__.create, checkfirst=True)

    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/popular/{pp_id}/delete")
async def admin_delete_popular(
    pp_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < 10:
        return RedirectResponse(url="/login", status_code=303)
    await db.execute(delete(Popular).where(Popular.pp_id == pp_id))
    await db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/popular/clear")
async def admin_clear_popular(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if request.session.get("mb_level", 1) < 10:
        return RedirectResponse(url="/login", status_code=303)
    await db.execute(delete(Popular))
    await db.commit()
    return RedirectResponse(url="/admin", status_code=303)
