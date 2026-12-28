"""Texts of the mails, in Thai and English in one message: the language of somebody who has no
account yet is unknown."""

from collections.abc import Callable

type UrlOf = Callable[[str], str]


def invitation(company: str, link: str) -> tuple[str, str]:
    subject = "คำเชิญเข้าร่วมระบบ MRP / Invitation to MRP"
    body = f"""คุณได้รับเชิญให้เข้าร่วม {company} ในระบบ MRP
เปิดลิงก์นี้ภายใน 7 วัน ลิงก์ใช้ได้เพียงครั้งเดียว:

You are invited to join {company} in MRP.
Open this link within 7 days. It works once:

{link}
"""
    return subject, body


def password_reset(link: str) -> tuple[str, str]:
    subject = "ตั้งรหัสผ่านใหม่ / Set a new password"
    body = f"""เปิดลิงก์นี้ภายใน 60 นาทีเพื่อตั้งรหัสผ่านใหม่ ลิงก์ใช้ได้เพียงครั้งเดียว
หากคุณไม่ได้ขอ ไม่ต้องดำเนินการใด ๆ รหัสผ่านเดิมยังใช้ได้

Open this link within 60 minutes to set a new password. It works once.
If you did not ask for it, do nothing: your password stays the same.

{link}
"""
    return subject, body
