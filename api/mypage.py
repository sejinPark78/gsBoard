from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from core.database import get_async_db
from core.theme import render_themed_template

from api.admin import hash_pw as make_pw

router = APIRouter()


@router.get("/mypage", response_class=HTMLResponse)
async def mypage_form(
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    """로그인한 회원의 개인정보 및 비밀번호 수정 화면"""
    mb_id = request.session.get("mb_id")
    if not mb_id:
        return RedirectResponse(url="/login", status_code=303)

    member = (
        await db.execute(
            text("SELECT mb_no, mb_id, mb_name, mb_nick, mb_email, mb_hp, mb_addr1, mb_level, mb_datetime, mb_point FROM gs_member WHERE mb_id = :id LIMIT 1"),
            {"id": mb_id},
        )
    ).mappings().first()

    if not member:
        return RedirectResponse(url="/", status_code=303)

    return render_themed_template(
        request,
        "mypage.html",
        {
            "title": "내 정보 수정",
            "member": dict(member),
        },
    )


@router.post("/mypage/update")
async def mypage_update(
    request: Request,
    mb_nick: str = Form(...),
    mb_email: str = Form(default=""),
    mb_hp: str = Form(default=""),
    mb_addr1: str = Form(default=""),
    new_password: str = Form(default=""),
    new_password_confirm: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    mb_id = request.session.get("mb_id")
    if not mb_id:
        return RedirectResponse(url="/login", status_code=303)

    clean_nick = mb_nick.strip() or mb_id
    clean_email = mb_email.strip()
    clean_hp = mb_hp.strip()
    clean_addr = mb_addr1.strip()
    pw1 = new_password.strip()
    pw2 = new_password_confirm.strip()

    if pw1:
        if pw1 != pw2:
            return RedirectResponse(url="/mypage?err=pw_mismatch", status_code=303)
        if len(pw1) < 2:
            return RedirectResponse(url="/mypage?err=pw_short", status_code=303)
        hashed = make_pw(pw1)
        await db.execute(
            text(
                "UPDATE gs_member SET mb_nick=:nick, mb_email=:email, mb_hp=:hp, mb_addr1=:addr, mb_password=:pw WHERE mb_id=:id"
            ),
            {"nick": clean_nick, "email": clean_email, "hp": clean_hp, "addr": clean_addr, "pw": hashed, "id": mb_id},
        )
    else:
        await db.execute(
            text(
                "UPDATE gs_member SET mb_nick=:nick, mb_email=:email, mb_hp=:hp, mb_addr1=:addr WHERE mb_id=:id"
            ),
            {"nick": clean_nick, "email": clean_email, "hp": clean_hp, "addr": clean_addr, "id": mb_id},
        )

    # 교인등록부(gs_church_member)에도 동일 이름의 교인이 있으면 연락처/주소/이메일 자동 동기화
    await db.execute(
        text(
            "UPDATE gs_church_member SET "
            "cm_phone = COALESCE(NULLIF(:hp, ''), cm_phone), "
            "cm_addr = COALESCE(NULLIF(:addr, ''), cm_addr), "
            "cm_email = COALESCE(NULLIF(:email, ''), cm_email) "
            "WHERE cm_name = :id"
        ),
        {"hp": clean_hp, "addr": clean_addr, "email": clean_email, "id": mb_id},
    )

    await db.commit()
    request.session["mb_nick"] = clean_nick
    return RedirectResponse(url="/mypage?saved=1", status_code=303)
