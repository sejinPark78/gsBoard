from datetime import date
from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from core.database import get_async_db
from core.theme import get_available_themes, render_themed_template

router = APIRouter()
PASTOR_LEVEL = 6  # Lv.6 교역자/목사 및 Lv.7 최고관리자 전용


def is_pastor(request: Request) -> bool:
    return int(request.session.get("mb_level", 1)) >= PASTOR_LEVEL


@router.get("/pastoral", response_class=HTMLResponse)
async def pastoral_home(
    request: Request,
    tab: str = "members",
    q: str = "",
    db: AsyncSession = Depends(get_async_db),
):
    """교역자 전용 비밀 공간: 교인등록부 & 목회일지(심방기록)"""
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    q_clean = q.strip()

    # 1) 교인등록 목록 조회
    if q_clean and tab == "members":
        m_rows = (
            await db.execute(
                text(
                    "SELECT * FROM gs_church_member "
                    "WHERE cm_name LIKE :q OR cm_phone LIKE :q OR cm_addr LIKE :q OR cm_duty LIKE :q OR cm_baptism_type LIKE :q OR cm_memo LIKE :q "
                    "ORDER BY cm_id DESC"
                ),
                {"q": f"%{q_clean}%"},
            )
        ).mappings().all()
    else:
        m_rows = (
            await db.execute(text("SELECT * FROM gs_church_member ORDER BY cm_id DESC"))
        ).mappings().all()

    # 2) 목회일지(심방기록) 목록 조회
    if q_clean and tab == "logs":
        l_rows = (
            await db.execute(
                text(
                    "SELECT * FROM gs_pastoral_log "
                    "WHERE pl_author LIKE :q OR pl_bible LIKE :q OR pl_content LIKE :q OR pl_memo LIKE :q OR pl_date LIKE :q "
                    "ORDER BY pl_date DESC, pl_id DESC"
                ),
                {"q": f"%{q_clean}%"},
            )
        ).mappings().all()
    else:
        l_rows = (
            await db.execute(text("SELECT * FROM gs_pastoral_log ORDER BY pl_date DESC, pl_id DESC"))
        ).mappings().all()

    return render_themed_template(
        request,
        "pastoral.html",
        {
            "title": "교역자 전용 목회·교인 관리실",
            "tab": tab,
            "q": q_clean,
            "members": [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in m_rows],
            "logs": [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in l_rows],
            "today_str": date.today().isoformat(),
            "default_author": request.session.get("mb_nick") or request.session.get("mb_id") or "교역자",
        },
    )


from api.admin import hash_pw as make_pw

@router.post("/pastoral/members/save")
async def pastoral_member_save(
    request: Request,
    cm_id: str = Form(default=""),
    cm_name: str = Form(...),
    cm_phone: str = Form(default=""),
    cm_addr: str = Form(default=""),
    cm_duty: str = Form(default="성도"),
    cm_duty_date: str = Form(default=""),
    cm_reg_date: str = Form(default=""),
    cm_email: str = Form(default=""),
    cm_baptism_type: str = Form(default="세례교인"),
    cm_baptism_date: str = Form(default=""),
    cm_memo: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    clean_name = cm_name.strip()
    params = {
        "name": clean_name,
        "phone": cm_phone.strip(),
        "addr": cm_addr.strip(),
        "duty": cm_duty.strip(),
        "duty_dt": cm_duty_date.strip(),
        "reg_dt": cm_reg_date.strip(),
        "email": cm_email.strip(),
        "b_type": cm_baptism_type.strip(),
        "b_dt": cm_baptism_date.strip(),
        "memo": cm_memo.strip(),
    }

    if cm_id.strip().isdigit():
        params["id"] = int(cm_id.strip())
        await db.execute(
            text(
                "UPDATE gs_church_member SET "
                "cm_name=:name, cm_phone=:phone, cm_addr=:addr, cm_duty=:duty, cm_duty_date=:duty_dt, "
                "cm_reg_date=:reg_dt, cm_email=:email, cm_baptism_type=:b_type, cm_baptism_date=:b_dt, cm_memo=:memo "
                "WHERE cm_id=:id"
            ),
            params,
        )
    else:
        await db.execute(
            text(
                "INSERT INTO gs_church_member "
                "(cm_name, cm_phone, cm_addr, cm_duty, cm_duty_date, cm_reg_date, cm_email, cm_baptism_type, cm_baptism_date, cm_memo) "
                "VALUES (:name, :phone, :addr, :duty, :duty_dt, :reg_dt, :email, :b_type, :b_dt, :memo)"
            ),
            params,
        )

    # 홈페이지 로그인 계정(gs_member) 자동 생성 또는 정회원(Lv.3) 승격 동기화
    # ID = 교인이름, 초기 PW = 교인이름, 등급 = 3 (정회원)
    if clean_name:
        existing_mb = (
            await db.execute(text("SELECT mb_no, mb_level FROM gs_member WHERE mb_id = :mb_id LIMIT 1"), {"mb_id": clean_name})
        ).mappings().first()

        if existing_mb:
            new_lv = max(3, int(existing_mb["mb_level"] or 2))
            await db.execute(
                text(
                    "UPDATE gs_member SET mb_level = :lv, "
                    "mb_email = COALESCE(NULLIF(:email, ''), mb_email), "
                    "mb_hp = COALESCE(NULLIF(:hp, ''), mb_hp), "
                    "mb_addr1 = COALESCE(NULLIF(:addr, ''), mb_addr1) "
                    "WHERE mb_id = :mb_id"
                ),
                {"lv": new_lv, "email": params["email"], "hp": params["phone"], "addr": params["addr"], "mb_id": clean_name},
            )
        else:
            hashed_pw = make_pw(clean_name)
            await db.execute(
                text(
                    "INSERT INTO gs_member "
                    "(mb_id, mb_password, mb_name, mb_nick, mb_email, mb_hp, mb_addr1, mb_level, mb_datetime, mb_open, mb_mailling, mb_sms) "
                    "VALUES (:mb_id, :pw, :name, :nick, :email, :hp, :addr, 3, NOW(), 1, 1, 1)"
                ),
                {
                    "mb_id": clean_name,
                    "pw": hashed_pw,
                    "name": clean_name,
                    "nick": clean_name,
                    "email": params["email"],
                    "hp": params["phone"],
                    "addr": params["addr"],
                },
            )

    await db.commit()
    return RedirectResponse(url="/pastoral?tab=members&saved=1", status_code=303)


@router.post("/pastoral/members/{cm_id}/delete")
async def pastoral_member_delete(
    cm_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)
    await db.execute(text("DELETE FROM gs_church_member WHERE cm_id = :id"), {"id": cm_id})
    await db.commit()
    return RedirectResponse(url="/pastoral?tab=members&deleted=1", status_code=303)


@router.post("/pastoral/logs/save")
async def pastoral_log_save(
    request: Request,
    pl_id: str = Form(default=""),
    pl_date: str = Form(default=""),
    pl_author: str = Form(default=""),
    pl_bible: str = Form(default=""),
    pl_hymn: str = Form(default=""),
    pl_content: str = Form(default=""),
    pl_memo: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    # 날짜 입력이 없을 시 자동으로 오늘 날짜 입력
    final_date = pl_date.strip() or date.today().isoformat()
    final_author = pl_author.strip() or request.session.get("mb_nick") or request.session.get("mb_id") or "교역자"

    params = {
        "dt": final_date,
        "author": final_author,
        "bible": pl_bible.strip(),
        "hymn": pl_hymn.strip(),
        "content": pl_content.strip(),
        "memo": pl_memo.strip(),
    }

    if pl_id.strip().isdigit():
        params["id"] = int(pl_id.strip())
        await db.execute(
            text(
                "UPDATE gs_pastoral_log SET "
                "pl_date=:dt, pl_author=:author, pl_bible=:bible, pl_hymn=:hymn, pl_content=:content, pl_memo=:memo "
                "WHERE pl_id=:id"
            ),
            params,
        )
    else:
        await db.execute(
            text(
                "INSERT INTO gs_pastoral_log (pl_date, pl_author, pl_bible, pl_hymn, pl_content, pl_memo) "
                "VALUES (:dt, :author, :bible, :hymn, :content, :memo)"
            ),
            params,
        )
    await db.commit()
    return RedirectResponse(url="/pastoral?tab=logs&saved=1", status_code=303)


@router.post("/pastoral/logs/{pl_id}/delete")
async def pastoral_log_delete(
    pl_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)
    await db.execute(text("DELETE FROM gs_pastoral_log WHERE pl_id = :id"), {"id": pl_id})
    await db.commit()
    return RedirectResponse(url="/pastoral?tab=logs&deleted=1", status_code=303)
