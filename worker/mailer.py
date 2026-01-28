"""
邮件服务 - SMTP 和 AWS SES
"""

import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

try:
    import boto3
    HAS_BOTO3 = True
except ImportError:
    HAS_BOTO3 = False


class EmailSender:
    """邮件发送服务"""
    
    def __init__(self, backend: str = "smtp"):
        self.backend = backend.lower()
        self.from_email = os.getenv("FROM_EMAIL", "noreply@newspulse.ai")
        
        if self.backend == "ses" and HAS_BOTO3:
            self.ses = boto3.client(
                'ses',
                region_name=os.getenv('AWS_REGION', 'us-east-1'),
                aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
                aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
            )
        elif self.backend == "smtp":
            self.smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
            self.smtp_port = int(os.getenv("SMTP_PORT", 587))
            self.smtp_user = os.getenv("SMTP_USER")
            self.smtp_password = os.getenv("SMTP_PASSWORD")
    
    def send_digest(self, to_email: str, date_local: str, html_content: str) -> bool:
        """发送日报邮件"""
        subject = f"📰 NewsPulse Daily Digest - {date_local}"
        return self._send_email(to_email, subject, html_content)
    
    def send_alert(self, to_email: str, title: str, score: float, links: list) -> bool:
        """发送实时推送邮件"""
        subject = f"🔔 NewsPulse Alert: {title}"
        
        # 构建 HTML
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; color: #333; }}
                .header {{ background: #1f2937; color: white; padding: 20px; text-align: center; }}
                .content {{ padding: 20px; }}
                .score {{ background: #f0f0f0; padding: 10px; border-left: 4px solid #3b82f6; margin: 10px 0; }}
                .links {{ margin: 20px 0; }}
                .link-item {{ margin: 10px 0; padding: 10px; background: #f9fafb; border-left: 4px solid #10b981; }}
                .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding-top: 20px; border-top: 1px solid #eee; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h2>🔔 NewsPulse Alert</h2>
            </div>
            <div class="content">
                <h3>{title}</h3>
                <div class="score">
                    <strong>📊 Importance Score:</strong> {score:.2f}/10
                </div>
                <div class="links">
                    <h4>Related Articles:</h4>
        """
        
        for i, link in enumerate(links[:5], 1):
            url = link.get('url', '#')
            source = link.get('source', 'Unknown')
            html += f'<div class="link-item">{i}. <a href="{url}">{source}</a></div>'
        
        html += """
                </div>
            </div>
            <div class="footer">
                <p>NewsPulse - Smart News Intelligence Engine</p>
                <p>Unsubscribe: <a href="#">Manage preferences</a></p>
            </div>
        </body>
        </html>
        """
        
        return self._send_email(to_email, subject, html)
    
    def _send_email(self, to_email: str, subject: str, html_content: str) -> bool:
        """内部方法：发送邮件"""
        try:
            if self.backend == "ses":
                return self._send_via_ses(to_email, subject, html_content)
            else:
                return self._send_via_smtp(to_email, subject, html_content)
        except Exception as e:
            print(f"❌ Email send failed: {e}")
            return False
    
    def _send_via_smtp(self, to_email: str, subject: str, html_content: str) -> bool:
        """通过 SMTP 发送"""
        try:
            # 构建消息
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = self.from_email
            msg['To'] = to_email
            
            # 纯文本部分（备选）
            text_part = MIMEText("View this email in HTML", 'plain', 'utf-8')
            msg.attach(text_part)
            
            # HTML 部分
            html_part = MIMEText(html_content, 'html', 'utf-8')
            msg.attach(html_part)
            
            # 发送
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_user, self.smtp_password)
                server.send_message(msg)
            
            print(f"✅ Email sent to {to_email}")
            return True
        except Exception as e:
            print(f"❌ SMTP failed: {e}")
            return False
    
    def _send_via_ses(self, to_email: str, subject: str, html_content: str) -> bool:
        """通过 AWS SES 发送"""
        try:
            self.ses.send_email(
                Source=self.from_email,
                Destination={'ToAddresses': [to_email]},
                Message={
                    'Subject': {'Data': subject, 'Charset': 'UTF-8'},
                    'Body': {'Html': {'Data': html_content, 'Charset': 'UTF-8'}}
                }
            )
            print(f"✅ Email sent to {to_email} via SES")
            return True
        except Exception as e:
            print(f"❌ SES failed: {e}")
            return False


# 全局实例
mailer = EmailSender(backend=os.getenv("EMAIL_BACKEND", "smtp"))
