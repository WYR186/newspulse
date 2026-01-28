"""
推送服务 - Telegram / Discord / Pushover
"""

import os
import asyncio
import httpx
from typing import Optional, List, Dict
from abc import ABC, abstractmethod


class PusherBase(ABC):
    """推送器基类"""
    
    @abstractmethod
    async def send_alert(self, title: str, score: float, links: List[Dict], reason: str) -> bool:
        """发送推送"""
        pass


class TelegramPusher(PusherBase):
    """Telegram 推送"""
    
    def __init__(self):
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID")
        self.api_url = f"https://api.telegram.org/bot{self.token}"
    
    async def send_alert(self, title: str, score: float, links: List[Dict], reason: str) -> bool:
        """发送事件推送到 Telegram"""
        if not self.token or not self.chat_id:
            print("❌ Telegram: Token or Chat ID not configured")
            return False
        
        try:
            # 构建消息
            msg = f"🔔 *{title}*\n"
            msg += f"📊 Score: `{score:.2f}`\n"
            msg += f"💡 Reason: {reason}\n\n"
            msg += "🔗 Links:\n"
            for i, link in enumerate(links[:3], 1):  # 最多 3 个链接
                source = link.get("source", "Unknown")
                url = link.get("url", "")
                msg += f"{i}. [{source}]({url})\n"
            
            # 通过 HTTP 发送
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{self.api_url}/sendMessage",
                    json={
                        "chat_id": self.chat_id,
                        "text": msg,
                        "parse_mode": "Markdown"
                    },
                    timeout=10
                )
                
                if resp.status_code == 200:
                    return True
                else:
                    print(f"❌ Telegram API error: {resp.text}")
                    return False
        except Exception as e:
            print(f"❌ Telegram push failed: {e}")
            return False


class DiscordPusher(PusherBase):
    """Discord Webhook 推送"""
    
    def __init__(self):
        self.webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
    
    async def send_alert(self, title: str, score: float, links: List[Dict], reason: str) -> bool:
        """发送到 Discord"""
        if not self.webhook_url:
            print("❌ Discord: Webhook URL not configured")
            return False
        
        try:
            fields = [
                {"name": "📊 Score", "value": f"{score:.2f}", "inline": True},
                {"name": "💡 Reason", "value": reason, "inline": False},
            ]
            
            for i, link in enumerate(links[:3], 1):
                fields.append({
                    "name": f"🔗 Link {i}",
                    "value": f"[{link.get('source', 'Unknown')}]({link.get('url', '')})",
                    "inline": False
                })
            
            payload = {
                "embeds": [{
                    "title": f"🔔 {title}",
                    "color": 3447003,  # 蓝色
                    "fields": fields
                }]
            }
            
            async with httpx.AsyncClient() as client:
                resp = await client.post(self.webhook_url, json=payload, timeout=10)
                return resp.status_code == 204
        except Exception as e:
            print(f"❌ Discord push failed: {e}")
            return False


class PushoverPusher(PusherBase):
    """Pushover 推送"""
    
    def __init__(self):
        self.token = os.getenv("PUSHOVER_APP_TOKEN")
        self.user_key = os.getenv("PUSHOVER_USER_KEY")
        self.api_url = "https://api.pushover.net/1/messages.json"
    
    async def send_alert(self, title: str, score: float, links: List[Dict], reason: str) -> bool:
        """发送到 Pushover"""
        if not self.token or not self.user_key:
            print("❌ Pushover: Token or User Key not configured")
            return False
        
        try:
            message = f"{title}\n\nScore: {score:.2f}\nReason: {reason}"
            
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    self.api_url,
                    data={
                        "token": self.token,
                        "user": self.user_key,
                        "title": title[:250],
                        "message": message[:1024],
                        "priority": 1
                    },
                    timeout=10
                )
                return resp.status_code == 200
        except Exception as e:
            print(f"❌ Pushover push failed: {e}")
            return False


def get_pusher(channel: str = "telegram") -> Optional[PusherBase]:
    """获取推送器实例"""
    channel = channel.lower()
    if channel == "telegram":
        return TelegramPusher()
    elif channel == "discord":
        return DiscordPusher()
    elif channel == "pushover":
        return PushoverPusher()
    return None


# 同步包装（供 tasks.py 使用）
def send_alert_sync(channel: str, title: str, score: float, links: List[Dict], reason: str) -> bool:
    """同步发送推送"""
    try:
        pusher = get_pusher(channel)
        if not pusher:
            return False
        loop = asyncio.new_event_loop()
        result = loop.run_until_complete(pusher.send_alert(title, score, links, reason))
        loop.close()
        return result
    except Exception as e:
        print(f"❌ Push failed: {e}")
        return False
