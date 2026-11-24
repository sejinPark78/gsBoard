import os
import io
import time
from datetime import datetime, date
from PIL import Image
from fastapi import APIRouter, Depends, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from core.database import get_async_db
from core.theme import render_themed_template
from api.admin import hash_pw as make_pw

router = APIRouter()

PASTOR_MIN_LEVEL = 6


def is_pastor(request: Request) -> bool:
    return int(request.session.get("mb_level", 1)) >= PASTOR_MIN_LEVEL


async def ensure_pastoral_tables(db: AsyncSession):
    """교인등록부 및 목회일지(심방기록부) 전용 테이블 자동 보장"""
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS gs_church_member (
                cm_id INT AUTO_INCREMENT PRIMARY KEY,
                cm_name VARCHAR(50) NOT NULL DEFAULT '',
                cm_photo VARCHAR(255) NOT NULL DEFAULT '',
                cm_phone VARCHAR(50) NOT NULL DEFAULT '',
                cm_birth VARCHAR(20) NOT NULL DEFAULT '',
                cm_addr VARCHAR(255) NOT NULL DEFAULT '',
                cm_duty VARCHAR(50) NOT NULL DEFAULT '성도',
                cm_duty_date VARCHAR(20) NOT NULL DEFAULT '',
                cm_reg_date VARCHAR(20) NOT NULL DEFAULT '',
                cm_email VARCHAR(100) NOT NULL DEFAULT '',
                cm_baptism_type VARCHAR(30) NOT NULL DEFAULT '세례교인',
                cm_baptism_date VARCHAR(20) NOT NULL DEFAULT '',
                cm_memo TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """
        )
    )
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS gs_pastoral_log (
                pl_id INT AUTO_INCREMENT PRIMARY KEY,
                pl_date VARCHAR(20) NOT NULL DEFAULT '',
                pl_category VARCHAR(30) NOT NULL DEFAULT '일반심방',
                pl_target_name VARCHAR(100) NOT NULL DEFAULT '',
                pl_pastor_name VARCHAR(50) NOT NULL DEFAULT '',
                pl_scripture VARCHAR(100) NOT NULL DEFAULT '',
                pl_content TEXT,
                pl_prayer TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """
        )
    )
    await db.commit()


def get_upcoming_birthdays(members: list[dict], days_ahead: int = 7) -> list[dict]:
    """오늘부터 days_ahead일 이내에 생일이 돌아오는 교인 목록 계산"""
    today = date.today()
    upcoming = []
    for m in members:
        b_str = (m.get("cm_birth") or "").strip()
        if len(b_str) < 10:
            continue
        try:
            parts = b_str.replace(".", "-").replace("/", "-").split("-")
            b_month, b_day = int(parts[1]), int(parts[2])
            try:
                this_year_bday = date(today.year, b_month, b_day)
            except ValueError:
                # 2월 29일 생일 윤년 보정
                this_year_bday = date(today.year, 2, 28)

            if this_year_bday < today:
                try:
                    next_bday = date(today.year + 1, b_month, b_day)
                except ValueError:
                    next_bday = date(today.year + 1, 2, 28)
            else:
                next_bday = this_year_bday

            diff = (next_bday - today).days
            if 0 <= diff <= days_ahead:
                item = dict(m)
                item["d_day"] = diff
                item["bday_md"] = f"{b_month}월 {b_day}일"
                upcoming.append(item)
        except Exception:
            continue

    upcoming.sort(key=lambda x: (x["d_day"], x.get("cm_name", "")))
    return upcoming


@router.get("/pastoral", response_class=HTMLResponse)
async def pastoral_home(
    request: Request,
    tab: str = "members",
    q: str = "",
    saved: int = 0,
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    await ensure_pastoral_tables(db)

    kw = f"%{q.strip()}%" if q.strip() else ""
    if kw:
        m_rows = (
            await db.execute(
                text(
                    "SELECT * FROM gs_church_member "
                    "WHERE cm_name LIKE :kw OR cm_phone LIKE :kw OR cm_duty LIKE :kw OR cm_addr LIKE :kw OR cm_baptism_type LIKE :kw OR cm_birth LIKE :kw OR cm_memo LIKE :kw "
                    "ORDER BY cm_name ASC, cm_id DESC"
                ),
                {"kw": kw},
            )
        ).mappings().all()
        l_rows = (
            await db.execute(
                text(
                    "SELECT * FROM gs_pastoral_log "
                    "WHERE pl_target_name LIKE :kw OR pl_category LIKE :kw OR pl_pastor_name LIKE :kw OR pl_content LIKE :kw OR pl_prayer LIKE :kw "
                    "ORDER BY pl_date DESC, pl_id DESC"
                ),
                {"kw": kw},
            )
        ).mappings().all()
    else:
        m_rows = (
            await db.execute(text("SELECT * FROM gs_church_member ORDER BY cm_name ASC, cm_id DESC"))
        ).mappings().all()
        l_rows = (
            await db.execute(text("SELECT * FROM gs_pastoral_log ORDER BY pl_date DESC, pl_id DESC"))
        ).mappings().all()

    all_members_rows = (
        await db.execute(text("SELECT * FROM gs_church_member ORDER BY cm_name ASC"))
    ).mappings().all()

    members_list = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in m_rows]
    logs_list = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in l_rows]
    all_members_clean = [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in all_members_rows]
    upcoming_birthdays = get_upcoming_birthdays(all_members_clean, days_ahead=7)

    return render_themed_template(
        request,
        "pastoral.html",
        {
            "title": "교역자 전용 목회·교인 관리실",
            "tab": tab,
            "q": q,
            "saved": saved,
            "members": members_list,
            "logs": logs_list,
            "upcoming_birthdays": upcoming_birthdays,
            "today_str": datetime.now().strftime("%Y-%m-%d"),
        },
    )


@router.post("/pastoral/members/save")
async def pastoral_member_save(
    request: Request,
    cm_id: str = Form(default=""),
    cm_name: str = Form(...),
    cm_phone: str = Form(default=""),
    cm_birth: str = Form(default=""),
    cm_addr: str = Form(default=""),
    cm_duty: str = Form(default="성도"),
    cm_duty_date: str = Form(default=""),
    cm_reg_date: str = Form(default=""),
    cm_email: str = Form(default=""),
    cm_baptism_type: str = Form(default="세례교인"),
    cm_baptism_date: str = Form(default=""),
    cm_memo: str = Form(default=""),
    existing_photo: str = Form(default=""),
    remove_photo: str = Form(default=""),
    photo_file: UploadFile = File(default=None),
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    clean_name = cm_name.strip()
    photo_url = existing_photo.strip()

    if remove_photo == "1":
        photo_url = ""
    elif photo_file and getattr(photo_file, "filename", ""):
        raw_bytes = await photo_file.read()
        if raw_bytes:
            os.makedirs("data/member_photo", exist_ok=True)
            fname = f"member_{int(time.time() * 1000)}.webp"
            fpath = os.path.join("data/member_photo", fname)
            try:
                img = Image.open(io.BytesIO(raw_bytes))
                if img.mode in ("RGBA", "P"):
                    img = img.convert("RGBA")
                else:
                    img = img.convert("RGB")
                # 정사각형 중앙 크롭 후 300x300 WebP 최적화
                w, h = img.size
                side = min(w, h)
                left = (w - side) // 2
                top = (h - side) // 2
                img = img.crop((left, top, left + side, top + side)).resize((300, 300), Image.Resampling.LANCZOS)
                img.save(fpath, "WEBP", quality=85)
                photo_url = f"/data/member_photo/{fname}"
            except Exception as e:
                print(f"⚠️ 교인 사진 변환 실패: {e}")

    params = {
        "name": clean_name,
        "photo": photo_url,
        "phone": cm_phone.strip(),
        "birth": cm_birth.strip(),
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
                "cm_name=:name, cm_photo=:photo, cm_phone=:phone, cm_birth=:birth, cm_addr=:addr, cm_duty=:duty, cm_duty_date=:duty_dt, "
                "cm_reg_date=:reg_dt, cm_email=:email, cm_baptism_type=:b_type, cm_baptism_date=:b_dt, cm_memo=:memo "
                "WHERE cm_id=:id"
            ),
            params,
        )
    else:
        await db.execute(
            text(
                "INSERT INTO gs_church_member "
                "(cm_name, cm_photo, cm_phone, cm_birth, cm_addr, cm_duty, cm_duty_date, cm_reg_date, cm_email, cm_baptism_type, cm_baptism_date, cm_memo) "
                "VALUES (:name, :photo, :phone, :birth, :addr, :duty, :duty_dt, :reg_dt, :email, :b_type, :b_dt, :memo)"
            ),
            params,
        )

    # 홈페이지 정회원(Lv.3) 계정 자동 생성/연동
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
    return RedirectResponse(url="/pastoral?tab=members&saved=1", status_code=303)


@router.post("/pastoral/logs/save")
async def pastoral_log_save(
    request: Request,
    pl_id: str = Form(default=""),
    pl_date: str = Form(...),
    pl_category: str = Form(default="일반심방"),
    pl_target_name: str = Form(...),
    pl_pastor_name: str = Form(default=""),
    pl_scripture: str = Form(default=""),
    pl_content: str = Form(default=""),
    pl_prayer: str = Form(default=""),
    db: AsyncSession = Depends(get_async_db),
):
    if not is_pastor(request):
        return RedirectResponse(url="/", status_code=303)

    pastor = pl_pastor_name.strip() or request.session.get("mb_nick", "교역자")
    params = {
        "dt": pl_date.strip(),
        "cat": pl_category.strip(),
        "target": pl_target_name.strip(),
        "pastor": pastor,
        "scrip": pl_scripture.strip(),
        "content": pl_content.strip(),
        "prayer": pl_prayer.strip(),
    }

    if pl_id.strip().isdigit():
        params["id"] = int(pl_id.strip())
        await db.execute(
            text(
                "UPDATE gs_pastoral_log SET "
                "pl_date=:dt, pl_category=:cat, pl_target_name=:target, pl_pastor_name=:pastor, "
                "pl_scripture=:scrip, pl_content=:content, pl_prayer=:prayer "
                "WHERE pl_id=:id"
            ),
            params,
        )
    else:
        await db.execute(
            text(
                "INSERT INTO gs_pastoral_log "
                "(pl_date, pl_category, pl_target_name, pl_pastor_name, pl_scripture, pl_content, pl_prayer) "
                "VALUES (:dt, :cat, :target, :pastor, :scrip, :content, :prayer)"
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
    return RedirectResponse(url="/pastoral?tab=logs&saved=1", status_code=303)
