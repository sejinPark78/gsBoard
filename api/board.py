from core.theme import render_themed_template
import io
import os
import re
import uuid
from urllib.parse import quote
from PIL import Image
from fastapi import APIRouter, Depends, Request, Form, File, UploadFile, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, delete, or_
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db
from core.models import Board, BoardNew, BoardFile, Popular, get_dynamic_write_model

router = APIRouter(prefix="/board", tags=["board"])
templates = Jinja2Templates(directory="templates")

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")
VIDEO_EXTS = (".mp4", ".webm", ".ogg", ".mov")

YOUTUBE_REGEX = re.compile(
    r'(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:watch\?v=|embed/|shorts/|live/)|youtu\.be/)([a-zA-Z0-9_-]{11})'
)


def is_image_path(path: str) -> bool:
    if not path:
        return False
    if "img.youtube.com" in path:
        return True
    return path.lower().endswith(IMAGE_EXTS)


def get_user_level(request: Request) -> int:
    lvl = request.session.get("mb_level", 1)
    return min(7, max(1, int(lvl))) if lvl else 1


def has_permission(request: Request, target_mb_id: str) -> bool:
    if request.session.get("mb_level", 0) >= 7:
        return True
    current_mb_id = request.session.get("mb_id")
    if current_mb_id and target_mb_id and current_mb_id == target_mb_id:
        return True
    return False


def is_valid_search_word(word: str) -> bool:
    w = word.strip()
    if len(w) < 2 or len(w) > 30:
        return False
    if re.match(r"^[\d\s\-\+\=\.\,]+$", w):
        return False
    spam_patterns = ["or ", "and ", "select ", "union ", "drop ", "--", "/*", "*/", "<script", "1=1", "0=0"]
    w_lower = w.lower()
    if any(p in w_lower for p in spam_patterns):
        return False
    return True


def strip_html(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"<[^>]+>", " ", text).strip()


def render_media_content(html: str) -> str:
    if not html:
        return ""

    def replace_anchor(match):
        url = match.group(1)
        yt_match = YOUTUBE_REGEX.search(url)
        if yt_match:
            vid = yt_match.group(1)
            return f'<div class="video-container"><iframe src="https://www.youtube.com/embed/{vid}" allowfullscreen></iframe></div>'
        return match.group(0)

    html = re.sub(r'<a[^>]+href="([^"]+)"[^>]*>.*?</a>', replace_anchor, html)

    def replace_raw_url(match):
        vid = match.group(1)
        return f'<div class="video-container"><iframe src="https://www.youtube.com/embed/{vid}" allowfullscreen></iframe></div>'

    html = re.sub(
        r'(?<!src=")(?<!href=")(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:watch\?v=|shorts/|live/)|youtu\.be/)([a-zA-Z0-9_-]{11})(?:[^\s<"]*)',
        replace_raw_url,
        html,
    )
    return html


def extract_thumbnail_from_post(post) -> str:
    """GS보드(wr_1) 및 기존 그누보드6 게시글(본문 img, wr_link1 유튜브, 본문 유튜브)에서 썸네일을 자동 추출합니다."""
    wr_1 = getattr(post, "wr_1", "") or ""
    if wr_1 and (wr_1.startswith("/") or wr_1.startswith("http")) and is_image_path(wr_1):
        return wr_1
    content = getattr(post, "wr_content", "") or ""
    img_match = re.search(r'<img[^>]+src=["\']([^"\'>]+)["\']', content)
    if img_match:
        return img_match.group(1)
    for text_field in [getattr(post, "wr_link1", ""), getattr(post, "wr_link2", ""), content]:
        if text_field:
            yt_match = YOUTUBE_REGEX.search(text_field)
            if yt_match:
                return f"https://img.youtube.com/vi/{yt_match.group(1)}/hqdefault.jpg"
    return ""


templates.env.filters["strip_html"] = strip_html
templates.env.filters["render_media"] = render_media_content
templates.env.filters["thumb"] = extract_thumbnail_from_post
templates.env.filters["is_image"] = is_image_path

def is_new_post(dt) -> bool:
    """작성 후 7일(168시간)이 지나지 않은 새 게시글인지 판별합니다."""
    if not dt:
        return False
    from datetime import datetime, timedelta
    return (datetime.now() - dt) <= timedelta(days=7)


def is_hot_post(hit) -> bool:
    """조회수 100회 이상인 인기 게시글인지 판별합니다."""
    try:
        return int(hit or 0) >= 100
    except (ValueError, TypeError):
        return False

templates.env.filters["is_new"] = is_new_post
templates.env.filters["is_hot"] = is_hot_post


async def save_image_as_webp(upload_file: UploadFile, bo_table: str) -> str:
    if not upload_file or not upload_file.filename:
        return ""
    contents = await upload_file.read()
    if not contents:
        return ""

    save_dir = f"data/file/{bo_table}"
    os.makedirs(save_dir, exist_ok=True)
    filename = f"{uuid.uuid4().hex[:12]}.webp"
    filepath = os.path.join(save_dir, filename)

    try:
        img = Image.open(io.BytesIO(contents))
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        if img.width > 1200:
            ratio = 1200 / float(img.width)
            new_height = int(float(img.height) * ratio)
            img = img.resize((1200, new_height), Image.Resampling.LANCZOS)
        img.save(filepath, "WEBP", quality=85, optimize=True)
        return f"/{filepath}"
    except Exception:
        ext = os.path.splitext(upload_file.filename)[1][:10]
        raw_path = os.path.join(save_dir, f"{uuid.uuid4().hex[:12]}{ext}")
        with open(raw_path, "wb") as f:
            f.write(contents)
        return f"/{raw_path}"


async def save_board_attachment(upload_file: UploadFile, bo_table: str, wr_id: int, bf_no: int, db: AsyncSession) -> str:
    """일반 첨부파일(.hwp, .pdf, .mp4, 이미지 등)을 저장하고 gs_board_file 레코드를 생성합니다."""
    if not upload_file or not upload_file.filename:
        return ""
    contents = await upload_file.read()
    if not contents:
        return ""

    save_dir = f"data/file/{bo_table}"
    os.makedirs(save_dir, exist_ok=True)
    orig_name = os.path.basename(upload_file.filename)
    ext = os.path.splitext(orig_name)[1].lower()[:10]

    # 이미지 파일이면 자동 WebP 최적화 저장
    if ext in IMAGE_EXTS:
        try:
            img = Image.open(io.BytesIO(contents))
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            if img.width > 1400:
                ratio = 1400 / float(img.width)
                img = img.resize((1400, int(float(img.height) * ratio)), Image.Resampling.LANCZOS)
            saved_name = f"{uuid.uuid4().hex[:16]}.webp"
            filepath = os.path.join(save_dir, saved_name)
            img.save(filepath, "WEBP", quality=85, optimize=True)
            filesize = os.path.getsize(filepath)
        except Exception:
            saved_name = f"{uuid.uuid4().hex[:16]}{ext}"
            filepath = os.path.join(save_dir, saved_name)
            with open(filepath, "wb") as f:
                f.write(contents)
            filesize = len(contents)
    else:
        saved_name = f"{uuid.uuid4().hex[:16]}{ext}"
        filepath = os.path.join(save_dir, saved_name)
        with open(filepath, "wb") as f:
            f.write(contents)
        filesize = len(contents)

    db.add(
        BoardFile(
            bo_table=bo_table,
            wr_id=wr_id,
            bf_no=bf_no,
            bf_source=orig_name,
            bf_file=saved_name,
            bf_download=0,
            bf_content="",
            bf_filesize=filesize,
        )
    )
    return f"/{filepath}" if is_image_path(saved_name) else ""


def extract_thumbnail_from_content(wr_content: str) -> str:
    img_match = re.search(r'<img[^>]+src="([^">]+)"', wr_content)
    if img_match:
        return img_match.group(1)
    yt_match = YOUTUBE_REGEX.search(wr_content)
    if yt_match:
        return f"https://img.youtube.com/vi/{yt_match.group(1)}/hqdefault.jpg"
    return ""


@router.post("/{bo_table}/upload-image")
async def editor_upload_image(
    bo_table: str,
    image: UploadFile = File(...),
):
    image_url = await save_image_as_webp(image, bo_table)
    if not image_url:
        raise HTTPException(status_code=400, detail="이미지 업로드 실패")
    return JSONResponse({"url": image_url})


@router.get("/{bo_table}/download/{wr_id}/{bf_no}")
async def download_board_file(
    bo_table: str,
    wr_id: int,
    bf_no: int,
    db: AsyncSession = Depends(get_async_db),
):
    """그누보드6 첨부파일(.hwp, .pdf, .mp4, 이미지 등)을 원본 한글 파일명(bf_source)으로 다운로드합니다."""
    bf = await db.scalar(
        select(BoardFile).where(
            BoardFile.bo_table == bo_table,
            BoardFile.wr_id == wr_id,
            BoardFile.bf_no == bf_no,
        )
    )
    if not bf or not bf.bf_file:
        raise HTTPException(status_code=404, detail="첨부파일 정보가 존재하지 않습니다.")

    clean_rel = bf.bf_file.lstrip("/")
    if clean_rel.startswith("data/file/"):
        file_path = clean_rel
    else:
        file_path = os.path.join("data", "file", bo_table, clean_rel)

    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="서버에 실제 파일이 존재하지 않습니다.")

    bf.bf_download = (bf.bf_download or 0) + 1
    await db.commit()

    orig_filename = bf.bf_source or os.path.basename(file_path)
    encoded_name = quote(orig_filename)
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"}
    return FileResponse(path=file_path, media_type="application/octet-stream", headers=headers)


@router.get("/{bo_table}", response_class=HTMLResponse)
async def board_list(
    bo_table: str,
    request: Request,
    q: str = Query(default="", description="검색어"),
    page: int = Query(default=1, ge=1, description="페이지 번호"),
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    if not board:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시판입니다.")
    if get_user_level(request) < (board.bo_read_level or 1):
        return HTMLResponse(f"<script>alert('글 읽기 권한(Lv.{board.bo_read_level} 이상)이 필요합니다. 로그인 후 이용해 주세요.'); location.href='/login';</script>", status_code=403)
    if get_user_level(request) < (board.bo_write_level or 1):
        return HTMLResponse(f"<script>alert('글쓰기 권한(Lv.{board.bo_write_level} 이상)이 없습니다.'); history.back();</script>", status_code=403)
    user_level = get_user_level(request)
    if user_level < (board.bo_list_level or 1):
        return HTMLResponse(f"<script>alert('목록 보기 권한(Lv.{board.bo_list_level} 이상)이 필요합니다.'); history.back();</script>", status_code=403)

    all_boards = (await db.scalars(select(Board).order_by(Board.bo_order.asc(), Board.bo_table.asc()))).all()
    WriteModel = get_dynamic_write_model(bo_table)

    base_stmt = select(WriteModel).where(WriteModel.wr_is_comment == 0)
    count_stmt = select(func.count()).select_from(WriteModel).where(WriteModel.wr_is_comment == 0)

    clean_q = q.strip()
    if clean_q:
        search_filter = or_(
            WriteModel.wr_subject.contains(clean_q),
            WriteModel.wr_content.contains(clean_q),
            WriteModel.wr_name.contains(clean_q),
        )
        base_stmt = base_stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

        if is_valid_search_word(clean_q):
            client_ip = request.client.host if request.client else "127.0.0.1"
            db.add(Popular(pp_word=clean_q, pp_ip=client_ip))
            await db.commit()

    page_size = 12
    total_count = await db.scalar(count_stmt) or 0
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    offset = (page - 1) * page_size

    stmt = base_stmt.order_by(WriteModel.wr_id.desc()).offset(offset).limit(page_size)
    posts = (await db.scalars(stmt)).all()

    # 첨부파일(gs_board_file) 조회 및 이미지 썸네일 / 일반 문서 첨부파일 구분 매핑
    post_ids = [p.wr_id for p in posts]
    file_info_map = {}
    if post_ids:
        bf_stmt = (
            select(BoardFile)
            .where(
                BoardFile.bo_table == bo_table,
                BoardFile.wr_id.in_(post_ids),
                BoardFile.bf_file != "",
            )
            .order_by(BoardFile.bf_no.asc())
        )
        bfiles = (await db.scalars(bf_stmt)).all()
        for bf in bfiles:
            info = file_info_map.setdefault(bf.wr_id, {"thumb": "", "files": []})
            info["files"].append(bf.bf_source or bf.bf_file)
            if not info["thumb"] and is_image_path(bf.bf_file):
                clean_f = bf.bf_file.lstrip("/")
                info["thumb"] = f"/{clean_f}" if clean_f.startswith("data/file/") else f"/data/file/{bo_table}/{clean_f}"

    for p in posts:
        f_info = file_info_map.get(p.wr_id, {"thumb": "", "files": []})
        p.attached_files = f_info["files"]
        if not is_image_path(getattr(p, "wr_1", "")):
            p.wr_1 = ""
        if not p.wr_1:
            p.wr_1 = f_info["thumb"] or extract_thumbnail_from_post(p)

    pop_stmt = (
        select(Popular.pp_word, func.count(Popular.pp_id).label("cnt"))
        .group_by(Popular.pp_word)
        .order_by(func.count(Popular.pp_id).desc())
        .limit(7)
    )
    popular_keywords = [row[0] for row in (await db.execute(pop_stmt)).all()]

    return render_themed_template(
        request,
        "board_list.html",
        context={
            "board": board,
            "all_boards": all_boards,
            "posts": posts,
            "q": clean_q,
            "page": page,
            "total_pages": total_pages,
            "total_count": total_count,
            "popular_keywords": popular_keywords,
            "title": f"{board.bo_subject} - GS-Board",
        },
    )


@router.post("/{bo_table}/write")
async def board_write(
    bo_table: str,
    request: Request,
    wr_name: str = Form(...),
    wr_subject: str = Form(...),
    wr_content: str = Form(...),
    image_file: UploadFile | None = File(default=None),
    attach_files: list[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    if not board:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시판입니다.")

    image_url = await save_image_as_webp(image_file, bo_table) if (image_file and image_file.filename) else ""
    if not image_url:
        image_url = extract_thumbnail_from_content(wr_content)

    WriteModel = get_dynamic_write_model(bo_table)
    min_num = await db.scalar(select(func.min(WriteModel.wr_num)))
    next_num = (min_num - 1) if min_num is not None else -1

    mb_id = request.session.get("mb_id", "")
    new_post = WriteModel(
        wr_num=next_num,
        wr_subject=wr_subject,
        wr_content=wr_content,
        wr_name=wr_name,
        mb_id=mb_id,
        wr_file=1 if image_url else 0,
        wr_1=image_url,
        wr_ip=request.client.host if request.client else "127.0.0.1",
    )
    db.add(new_post)
    await db.flush()

    # 다중 첨부파일(.hwp, .pdf, .mp4, 추가 이미지 등) 저장
    bf_no = 0
    for uf in attach_files:
        if uf and uf.filename:
            thumb_candidate = await save_board_attachment(uf, bo_table, new_post.wr_id, bf_no, db)
            if thumb_candidate and not new_post.wr_1:
                new_post.wr_1 = thumb_candidate
            bf_no += 1

    if bf_no > 0:
        new_post.wr_file = bf_no + (1 if image_url else 0)

    new_post.wr_parent = new_post.wr_id
    board.bo_count_write += 1
    db.add(BoardNew(bo_table=bo_table, wr_id=new_post.wr_id, wr_parent=new_post.wr_id, mb_id=mb_id))

    await db.commit()
    return RedirectResponse(url=f"/board/{bo_table}/{new_post.wr_id}", status_code=303)


@router.get("/{bo_table}/{wr_id}", response_class=HTMLResponse)
async def board_view(
    bo_table: str,
    wr_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    if not board:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시판입니다.")

    WriteModel = get_dynamic_write_model(bo_table)
    post = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    if not post:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시글입니다.")

    post.wr_hit += 1
    await db.commit()

    bfiles = (await db.scalars(
        select(BoardFile)
        .where(BoardFile.bo_table == bo_table, BoardFile.wr_id == wr_id, BoardFile.bf_file != "")
        .order_by(BoardFile.bf_no.asc())
    )).all()

    # 각 첨부파일의 안전한 정적 URL 계산 (중복 경로 방지)
    for bf in bfiles:
        clean_f = bf.bf_file.lstrip("/")
        bf.static_url = f"/{clean_f}" if clean_f.startswith("data/file/") else f"/data/file/{bo_table}/{clean_f}"
        bf.is_image = is_image_path(bf.bf_file)
        bf.is_video = bf.bf_file.lower().endswith(VIDEO_EXTS)

    if getattr(post, "wr_link1", "") and post.wr_link1 not in (post.wr_content or ""):
        post.wr_content = f'<p><a href="{post.wr_link1}" target="_blank" class="text-indigo-600 underline">{post.wr_link1}</a></p>\n' + (post.wr_content or "")

    c_stmt = (
        select(WriteModel)
        .where(WriteModel.wr_parent == wr_id, WriteModel.wr_is_comment == 1)
        .order_by(WriteModel.wr_id.asc())
    )
    comments = (await db.scalars(c_stmt)).all()

    return render_themed_template(
        request,
        "board_view.html",
        context={
            "board": board,
            "post": post,
            "bfiles": bfiles,
            "comments": comments,
            "title": f"{post.wr_subject} - GS-Board",
        },
    )


@router.post("/{bo_table}/{wr_id}/good", response_class=HTMLResponse)
async def board_good(
    bo_table: str,
    wr_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    WriteModel = get_dynamic_write_model(bo_table)
    post = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    if not post:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시글입니다.")
    post.wr_good += 1
    await db.commit()
    return f'<span class="group-hover:scale-125 transition">👍</span><span>추천완료!</span><span class="px-2 py-0.5 rounded-full bg-indigo-600 text-white text-xs">{post.wr_good}</span>'


@router.post("/{bo_table}/{wr_id}/edit")
async def board_edit(
    bo_table: str,
    wr_id: int,
    request: Request,
    wr_subject: str = Form(...),
    wr_content: str = Form(...),
    image_file: UploadFile | None = File(default=None),
    attach_files: list[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_async_db),
):
    WriteModel = get_dynamic_write_model(bo_table)
    post = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    if not post:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시글입니다.")

    if not has_permission(request, post.mb_id):
        raise HTTPException(status_code=403, detail="작성자 본인 또는 관리자만 수정할 수 있습니다.")

    post.wr_subject = wr_subject
    post.wr_content = wr_content
    if image_file and image_file.filename:
        new_image_url = await save_image_as_webp(image_file, bo_table)
        if new_image_url:
            post.wr_1 = new_image_url
            post.wr_file = max(post.wr_file or 0, 1)
    else:
        extracted = extract_thumbnail_from_content(wr_content)
        if extracted and not post.wr_1:
            post.wr_1 = extracted

    # 추가 첨부파일 업로드 처리
    max_no = await db.scalar(
        select(func.max(BoardFile.bf_no)).where(BoardFile.bo_table == bo_table, BoardFile.wr_id == wr_id)
    )
    next_bf_no = (max_no + 1) if max_no is not None else 0
    added = 0
    for uf in attach_files:
        if uf and uf.filename:
            await save_board_attachment(uf, bo_table, wr_id, next_bf_no, db)
            next_bf_no += 1
            added += 1
    if added > 0:
        post.wr_file = (post.wr_file or 0) + added

    await db.commit()
    return RedirectResponse(url=f"/board/{bo_table}/{wr_id}", status_code=303)


@router.post("/{bo_table}/{wr_id}/comment", response_class=HTMLResponse)
async def board_comment_write(
    bo_table: str,
    wr_id: int,
    request: Request,
    wr_name: str = Form(...),
    wr_content: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    if board and get_user_level(request) < (board.bo_comment_level or 1):
        return HTMLResponse(f"<div class='p-3 rounded-xl bg-rose-50 text-rose-600 text-xs font-bold'>⚠️ 댓글 작성 권한(Lv.{board.bo_comment_level} 이상)이 없습니다.</div>", status_code=403)
    WriteModel = get_dynamic_write_model(bo_table)
    parent = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    if not parent:
        raise HTTPException(status_code=404, detail="원글이 존재하지 않습니다.")

    comment = WriteModel(
        wr_num=parent.wr_num,
        wr_parent=wr_id,
        wr_is_comment=1,
        wr_content=wr_content,
        wr_name=wr_name,
        mb_id=request.session.get("mb_id", ""),
        wr_ip=request.client.host if request.client else "127.0.0.1",
    )
    parent.wr_comment += 1
    if board:
        board.bo_count_comment += 1
    db.add(comment)
    await db.commit()

    if request.headers.get("HX-Request"):
        c_stmt = (
            select(WriteModel)
            .where(WriteModel.wr_parent == wr_id, WriteModel.wr_is_comment == 1)
            .order_by(WriteModel.wr_id.asc())
        )
        comments = (await db.scalars(c_stmt)).all()
        return render_themed_template(
            request,
            "partials/comments.html",
            context={"board": board, "post": parent, "comments": comments},
        )

    return RedirectResponse(url=f"/board/{bo_table}/{wr_id}", status_code=303)


@router.post("/{bo_table}/{wr_id}/comment/{comment_id}/delete", response_class=HTMLResponse)
async def board_comment_delete(
    bo_table: str,
    wr_id: int,
    comment_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    WriteModel = get_dynamic_write_model(bo_table)
    parent = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    comment = await db.scalar(select(WriteModel).where(WriteModel.wr_id == comment_id, WriteModel.wr_is_comment == 1))

    if not comment:
        raise HTTPException(status_code=404, detail="존재하지 않는 댓글입니다.")
    if not has_permission(request, comment.mb_id):
        raise HTTPException(status_code=403, detail="작성자 본인 또는 관리자만 삭제할 수 있습니다.")

    await db.execute(delete(WriteModel).where(WriteModel.wr_id == comment_id, WriteModel.wr_is_comment == 1))
    if parent and parent.wr_comment > 0:
        parent.wr_comment -= 1
    if board and board.bo_count_comment > 0:
        board.bo_count_comment -= 1
    await db.commit()

    c_stmt = (
        select(WriteModel)
        .where(WriteModel.wr_parent == wr_id, WriteModel.wr_is_comment == 1)
        .order_by(WriteModel.wr_id.asc())
    )
    comments = (await db.scalars(c_stmt)).all()
    return render_themed_template(
        request,
        "partials/comments.html",
        context={"board": board, "post": parent, "comments": comments},
    )


@router.post("/{bo_table}/{wr_id}/delete")
async def board_delete(
    bo_table: str,
    wr_id: int,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
):
    board = await db.scalar(select(Board).where(Board.bo_table == bo_table))
    WriteModel = get_dynamic_write_model(bo_table)
    post = await db.scalar(select(WriteModel).where(WriteModel.wr_id == wr_id))
    if not post:
        raise HTTPException(status_code=404, detail="존재하지 않는 게시글입니다.")

    if not has_permission(request, post.mb_id):
        raise HTTPException(status_code=403, detail="작성자 본인 또는 관리자만 삭제할 수 있습니다.")

    await db.execute(delete(WriteModel).where(WriteModel.wr_parent == wr_id))
    await db.execute(delete(BoardNew).where(BoardNew.bo_table == bo_table, BoardNew.wr_parent == wr_id))
    if board and board.bo_count_write > 0:
        board.bo_count_write -= 1
    await db.commit()

    return RedirectResponse(url=f"/board/{bo_table}", status_code=303)
