import os
import feedparser
import requests
from openai import OpenAI
from datetime import datetime

# ========== 配置（从环境变量读取，不写死） ==========
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC")

if not DEEPSEEK_API_KEY or not NTFY_TOPIC:
    raise SystemExit("缺少 DEEPSEEK_API_KEY 或 NTFY_TOPIC 环境变量")

RSS_SOURCES = {
    "美国": [
        "http://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/Americas.xml",
    ],
    "中国": [
        "http://www.xinhuanet.com/english/rss/worldnews.xml",
        "https://www.chinadaily.com.cn/rss/world_rss.xml",
    ],
    "俄罗斯": [
        "https://tass.com/rss/v2.xml",
        "https://www.rt.com/rss/",
    ],
    "英国": [
        "http://feeds.bbci.co.uk/news/uk/rss.xml",
        "https://www.theguardian.com/uk/rss",
    ],
    "法国": [
        "https://www.france24.com/en/rss",
        "https://www.lemonde.fr/rss/une.xml",
    ],
    "德国": [
        "https://www.dw.com/en/top-stories/s-9097/rss",
        "https://www.spiegel.de/international/index.rss",
    ],
    "日本": [
        "https://www.japantimes.co.jp/feed/",
        "https://www3.nhk.or.jp/nhkworld/en/news/rss/",
        "https://english.kyodonews.net/rss/all.xml",
        "https://mainichi.jp/english/rss/",
    ],
    "韩国": [
        "https://www.koreatimes.co.kr/www/rss/rss.xml",
        "https://en.yna.co.kr/RSS/news.xml",
        "https://www.koreaherald.com/rss/020000000000.xml",
    ],
    "印度": [
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        "https://www.thehindu.com/news/international/feeder/default.rss",
        "https://indianexpress.com/section/india/feed/",
        "https://feeds.feedburner.com/ndtvnews-top-stories",
    ],
    "台湾": [
        "https://www.cna.com.tw/rss/politics.xml",
        "https://news.ltn.com.tw/rss/politics.xml",
        "https://udn.com/rssfeed/news/2/6638?ch=news",
        "https://www.chinatimes.com/rss/politic.xml",
    ],
    "马来西亚": [
        "https://www.thestar.com.my/rss/News/Nation",
        "https://www.malaymail.com/feed/rss/malaysia",
        "https://www.freemalaysiatoday.com/feed/",
    ],
    "印尼": [
        "https://www.thejakartapost.com/rss",
        "https://en.antaranews.com/rss/news.xml",
        "https://www.tempo.co/rss",
    ],
    "越南": [
        "https://e.vnexpress.net/rss/news.rss",
        "https://vietnamnews.vn/rss/home.rss",
        "https://en.nhandan.vn/rss/home.rss",
    ],
}

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; NewsBot/1.0)"}


def fetch_headlines():
    all_news = {}
    for country, urls in RSS_SOURCES.items():
        titles = []
        for url in urls:
            try:
                resp = requests.get(url, headers=HEADERS, timeout=15)
                resp.raise_for_status()
                feed = feedparser.parse(resp.content)
                for entry in feed.entries[:5]:
                    title = entry.get("title", "").strip()
                    if title:
                        titles.append(title)
            except Exception as e:
                print(f"抓取失败 {url}: {e}")
        seen = set()
        unique = []
        for t in titles:
            if t not in seen:
                seen.add(t)
                unique.append(t)
        all_news[country] = unique[:8]
        print(f"{country}: 抓到 {len(all_news[country])} 条")
    return all_news


def summarize_with_deepseek(news_dict):
    client = OpenAI(
        api_key=DEEPSEEK_API_KEY,
        base_url="https://api.deepseek.com",
    )

    countries = list(news_dict.keys())
    group_size = 3
    summaries = []

    for i in range(0, len(countries), group_size):
        group = countries[i:i + group_size]
        raw_text = ""
        for c in group:
            titles = news_dict[c]
            if not titles:
                continue
            raw_text += f"\n【{c}】\n" + "\n".join(f"- {t}" for t in titles[:6])

        if not raw_text.strip():
            continue

        prompt = f"""以下是今天部分国家的新闻标题原始列表。请用中文整理成简洁的简报。

要求：
1. 按国家分组，每个国家选 2 条最重要的头条（日本可选 3 条），每条用一句话概括。
2. 保留关键信息（人物、动作、影响）。
3. 同一事件的不同报道合并为一条。
4. 不要加开头和结尾的客套话，直接输出分国简报。

原始标题：
{raw_text}
"""
        try:
            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": "你是一名严谨的国际新闻编辑，擅长从标题中提炼核心事实。"},
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                max_tokens=1200,
                temperature=0.3,
            )
            content = response.choices[0].message.content
            finish_reason = response.choices[0].finish_reason
            print(f"DeepSeek 分组 {group} 返回长度: {len(content) if content else 0}, finish_reason: {finish_reason}")
            if content and content.strip():
                summaries.append(content.strip())
            else:
                print(f"DeepSeek 空回传，使用原始标题代替: {group}")
                fallback = "\n".join(
                    f"【{c}】\n" + "\n".join(f"- {t}" for t in news_dict[c][:3])
                    for c in group if news_dict[c]
                )
                summaries.append(fallback)
        except Exception as e:
            print(f"DeepSeek 呼叫失败 ({group}): {e}")
            fallback = "\n".join(
                f"【{c}】\n" + "\n".join(f"- {t}" for t in news_dict[c][:3])
                for c in group if news_dict[c]
            )
            summaries.append(fallback)

    if not summaries:
        print("所有分组均无内容，返回空")
        return ""

    final_text = "今日全球要闻速览\n\n" + "\n\n".join(summaries) + "\n\n以上由 DeepSeek 自动整理"
    print(f"最终简报长度: {len(final_text)} 字符, {len(final_text.encode('utf-8'))} 字节")
    return final_text


def push_to_phone(message):
    print(f"准备推送到 topic: {NTFY_TOPIC}")
    print(f"briefing 长度: {len(message) if message else 0}")

    if not message:
        print("简报内容为空，跳过推送")
        return

    encoded = message.encode("utf-8")
    print(f"briefing 原始字节数: {len(encoded)}")

    max_bytes = 3800  # ntfy 上限约 4096 bytes，保守取 3800
    chunks = []
    while encoded:
        if len(encoded) <= max_bytes:
            chunks.append(encoded)
            break
        cut = encoded.rfind(b"\n", 0, max_bytes)
        if cut == -1 or cut < max_bytes // 2:
            cut = max_bytes
        else:
            cut += 1
        chunks.append(encoded[:cut])
        encoded = encoded[cut:]

    total = len(chunks)
    for i, chunk in enumerate(chunks, 1):
        title = "Global News Briefing" if total == 1 else f"Global News Briefing ({i}/{total})"
        resp = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=chunk,
            headers={
                "Title": title,
                "Priority": "3",
                "Tags": "newspaper",
                "Content-Type": "text/plain; charset=utf-8",
            },
            timeout=15,
        )
        print(f"ntfy 响应状态 ({i}/{total}): {resp.status_code}, 响应内容: {resp.text[:200]}")
        resp.raise_for_status()
    print("推送成功")


def daily_job():
    print(f"[{datetime.now()}] 开始抓取全球新闻...")
    news = fetch_headlines()
    if not any(news.values()):
        print("未抓到任何新闻，跳过")
        return
    briefing = summarize_with_deepseek(news)
    push_to_phone(briefing)
    print("今日简报已推送")


if __name__ == "__main__":
    daily_job()
