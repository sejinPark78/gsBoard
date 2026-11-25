import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired


def _get_serializer() -> URLSafeTimedSerializer:
    secret = os.getenv("SECRET_KEY", "gs-board-church-secret-key-2026")
    return URLSafeTimedSerializer(secret, salt="email-verify-salt")


def generate_verify_token(mb_id: str, email: str) -> str:
    s = _get_serializer()
    return s.dumps({"mb_id": mb_id, "email": email})


def verify_email_token(token: str, max_age: int = 86400) -> dict | None:
    """24시간(86400초) 유효한 이메일 인증 토큰 검증"""
    s = _get_serializer()
    try:
        return s.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def send_verification_email(to_email: str, mb_name: str, verify_url: str) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or 587)
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASSWORD", "").strip().replace(" ", "")

    if not smtp_user or not smtp_pass or not to_email:
        print(f"⚠️ SMTP 설정 누락으로 인증 메일 발송 보류: to={to_email}, url={verify_url}")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "[비봉중앙교회] 홈페이지 회원가입 이메일 인증 안내"
    msg["From"] = f"비봉중앙교회 <{smtp_user}>"
    msg["To"] = to_email

    html_body = f"""
    <div style="max-width:520px;margin:20px auto;padding:28px;border:1px solid #e2e8f0;border-radius:16px;font-family:'Malgun Gothic',sans-serif;color:#1e293b;">
        <h2 style="margin:0 0 12px;color:#1d4ed8;">✝️ 비봉중앙교회 회원가입 이메일 인증</h2>
        <p style="font-size:14px;line-height:1.6;">안녕하세요, <b>{mb_name}</b>님.<br>
        비봉중앙교회 홈페이지 회원가입을 진심으로 환영합니다.</p>
        <p style="font-size:14px;line-height:1.6;">아래 <b>[이메일 인증 완료하기]</b> 버튼을 클릭하시면 일반회원(Lv.2)으로 즉시 승격되어 정상 로그인이 가능합니다.</p>
        <div style="margin:24px 0;text-align:center;">
            <a href="{verify_url}" style="display:inline-block;padding:13px 26px;background:#2563eb;color:#ffffff;text-decoration:none;font-weight:bold;border-radius:10px;font-size:14px;">
                ✅ 이메일 인증 완료하기
            </a>
        </div>
        <p style="font-size:12px;color:#64748b;line-height:1.5;">
            ※ 본 메일은 발신전용이며, 인증 링크는 발송 후 24시간 동안 유효합니다.<br>
            ※ 본인이 가입하지 않으셨다면 이 메일을 무시하셔도 됩니다.
        </p>
    </div>
    """
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, [to_email], msg.as_string())
        print(f"✅ 인증 메일 발송 성공: {to_email}")
        return True
    except Exception as e:
        print(f"❌ 인증 메일 발송 실패 ({to_email}): {e}")
        return False
