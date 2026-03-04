#!/usr/bin/env python3
"""
Elfa Intel Telegram Bot — Crypto social intelligence in your chat.

All commands support both styles:
  /trending 4h        <- argument style
  /trending            <- sends inline buttons to pick timeframe

Commands:
  /start, /help       — Show help
  /ping               — API health check
  /trending [tf]      — Trending tokens
  /mentions TICKER [tf] — Top mentions for a ticker
  /search KEYWORDS [tf] — Keyword mention search
  /account USERNAME   — KOL / account smart stats
  /summary KEYWORDS [tf] — AI event summary (5 credits)
  /narratives [tf]    — Trending narratives (5 credits)
  /news TICKER [tf]   — Token news
  /cas [tf]           — Trending contract addresses
  /briefing [tf]      — Full market briefing
  /research TICKER [tf] — Token research report
  /chat MESSAGE       — Chat with Elfa AI
"""

import logging
import os
import traceback

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

import elfa_client as elfa

load_dotenv()

logging.basicConfig(
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN not set. Add it to your .env file.")

TIMEFRAMES = ["15m", "30m", "1h", "4h", "8h", "12h", "24h", "3d", "7d"]
DEFAULT_TF = "24h"


# -- Helpers --

def _tf_keyboard(command: str, extra: str = ""):
    """Build an inline keyboard with timeframe buttons."""
    buttons = []
    row = []
    for tf in TIMEFRAMES:
        cb = f"{command}|{tf}|{extra}" if extra else f"{command}|{tf}"
        row.append(InlineKeyboardButton(tf, callback_data=cb))
        if len(row) == 5:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


def _parse_args(text: str | None):
    """Parse command arguments, return list of args after the /command."""
    if not text:
        return []
    parts = text.strip().split()
    return parts[1:] if len(parts) > 1 else []


def _extract_tf(args: list[str], default: str = DEFAULT_TF) -> tuple[str, list[str]]:
    """Extract timeframe from args if present, return (tf, remaining_args)."""
    remaining = []
    tf = default
    for a in args:
        if a.lower() in TIMEFRAMES:
            tf = a.lower()
        else:
            remaining.append(a)
    return tf, remaining


def _esc(text: str) -> str:
    """Escape Markdown V2 special characters."""
    special = r"_*[]()~`>#+-=|{}.!\\"
    out = []
    for ch in str(text):
        if ch in special:
            out.append(f"\\{ch}")
        else:
            out.append(ch)
    return "".join(out)


def _mono(text: str) -> str:
    """Wrap text in monospace."""
    return f"`{_esc(str(text))}`"


def _bold(text: str) -> str:
    return f"*{_esc(str(text))}*"


async def _send(update: Update, text: str):
    """Send a message, falling back to plain text if Markdown fails."""
    target = update.callback_query.message if update.callback_query else update.message
    try:
        await target.reply_text(text, parse_mode=ParseMode.MARKDOWN_V2)
    except Exception:
        await target.reply_text(
            text.replace("*", "").replace("`", "").replace("\\", ""),
            parse_mode=None,
        )


async def _send_long(update: Update, text: str):
    """Send a long message, splitting at 4096 chars if needed."""
    chunks = [text[i : i + 4000] for i in range(0, len(text), 4000)]
    for chunk in chunks:
        await _send(update, chunk)


# -- Formatters --

def _fmt_tokens(data, tf):
    tokens = []
    if isinstance(data, dict):
        inner = data.get("data", {})
        if isinstance(inner, dict):
            tokens = inner.get("data", [])
        elif isinstance(inner, list):
            tokens = inner

    if not tokens:
        return f"{_bold('Trending Tokens')} \\({_esc(tf)}\\)\n\nNo data found\\."

    lines = [f"{_bold('Trending Tokens')} \\({_esc(tf)}\\)\n"]
    for i, t in enumerate(tokens[:20], 1):
        if not isinstance(t, dict):
            continue
        sym = t.get("token", "?").upper()
        count = t.get("current_count", "")
        prev = t.get("previous_count", "")
        change = t.get("change_percent")

        line = f"{_esc(str(i))}\\. {_bold(sym)}"
        if count:
            line += f"  mentions: {_mono(str(count))}"
        if prev:
            line += f"  prev: {_mono(str(prev))}"
        if change is not None:
            arrow = "+" if change >= 0 else ""
            line += f"  {_esc(arrow + str(round(change, 1)) + '%')}"
        lines.append(line)
    return "\n".join(lines)


def _fmt_tweet_list(items, title, tf, limit=10):
    if not isinstance(items, list) or not items:
        return f"{_bold(title)} \\({_esc(tf)}\\)\n\nNo data found\\."

    lines = [f"{_bold(title)} \\({_esc(tf)}\\)\n"]
    for i, m in enumerate(items[:limit], 1):
        if not isinstance(m, dict):
            continue
        acc = m.get("account", {})
        username = acc.get("username", "") if isinstance(acc, dict) else ""
        if not username:
            link_str = m.get("link", "")
            link_parts = link_str.split("x.com/")
            if len(link_parts) > 1:
                username = link_parts[1].split("/")[0]
        username = username or "unknown"
        link = m.get("link", "")
        likes = m.get("likeCount", 0)
        reposts = m.get("repostCount", 0)
        views = m.get("viewCount", 0)
        date = str(m.get("mentionedAt", ""))[:16]

        lines.append(f"{_esc(str(i))}\\. {_bold('@' + username)}")
        stats = f"   likes: {_mono(str(likes))}  reposts: {_mono(str(reposts))}  views: {_mono(str(views))}"
        lines.append(stats)
        if date:
            lines.append(f"   {_esc(date)}")
        if link:
            lines.append(f"   {_esc(link)}")
        lines.append("")
    return "\n".join(lines)


def _fmt_mentions(data, ticker, tf):
    items = data.get("data", []) if isinstance(data, dict) else []
    return _fmt_tweet_list(items, f"Top Mentions: {ticker.upper()}", tf)


def _fmt_search(data, keywords, tf):
    items = data.get("data", []) if isinstance(data, dict) else []
    return _fmt_tweet_list(items, f"Search: {keywords}", tf, limit=15)


def _fmt_news(data, ticker, tf):
    items = data.get("data", []) if isinstance(data, dict) else []
    return _fmt_tweet_list(items, f"News: {ticker.upper()}", tf)


def _fmt_account(data, username):
    info = data.get("data", {}) if isinstance(data, dict) else {}
    if not isinstance(info, dict) or not info:
        return f"{_bold('Account: @' + username)}\n\nNo data found\\."

    labels = {
        "followerCount": "Followers",
        "smartFollowerCount": "Smart Followers",
        "smartFollowingCount": "Smart Following",
        "averageEngagement": "Avg Engagement",
        "averageReach": "Avg Reach",
    }
    lines = [f"{_bold('Account: @' + username)}\n"]
    for key, label in labels.items():
        val = info.get(key)
        if val is not None:
            if isinstance(val, float):
                val = round(val, 4)
            lines.append(f"{_esc(label)}: {_mono(str(val))}")
    return "\n".join(lines)


def _fmt_summary(data, keywords, tf):
    items = data.get("data", []) if isinstance(data, dict) else []
    if not items:
        return f"{_bold('Event Summary: ' + keywords)} \\({_esc(tf)}\\)\n\nNo summary available\\."

    lines = [f"{_bold('Event Summary: ' + keywords)} \\({_esc(tf)}\\)\n"]
    for entry in (items if isinstance(items, list) else [items]):
        if isinstance(entry, dict):
            summary = entry.get("summary", "")
            links = entry.get("sourceLinks", [])
            lines.append(_esc(summary))
            if links:
                lines.append("")
                for link in links[:5]:
                    lines.append(f"  {_esc(str(link))}")
            lines.append("")
    return "\n".join(lines)


def _fmt_narratives(data, tf):
    inner = data.get("data", {}) if isinstance(data, dict) else {}
    items = inner.get("trending_narratives", []) if isinstance(inner, dict) else []
    if not items:
        return f"{_bold('Trending Narratives')} \\({_esc(tf)}\\)\n\nNo data found\\."

    lines = [f"{_bold('Trending Narratives')} \\({_esc(tf)}\\)\n"]
    for i, n in enumerate(items[:15], 1):
        if not isinstance(n, dict):
            continue
        narrative = n.get("narrative", "")
        source_links = n.get("source_links", [])
        lines.append(f"{_esc(str(i))}\\. {_bold(str(narrative)[:120])}")
        if source_links:
            for link in source_links[:3]:
                lines.append(f"   {_esc(str(link))}")
        lines.append("")
    return "\n".join(lines)


def _fmt_cas(data, platform, tf):
    inner = data.get("data", {}) if isinstance(data, dict) else {}
    items = inner.get("data", []) if isinstance(inner, dict) else []
    if not items:
        return f"{_bold('Trending CAs — ' + platform)} \\({_esc(tf)}\\)\n\nNo data found\\."

    lines = [f"{_bold('Trending CAs — ' + platform)} \\({_esc(tf)}\\)\n"]
    for i, ca in enumerate(items[:15], 1):
        if not isinstance(ca, dict):
            continue
        addr = ca.get("contractAddress", "?")
        chain = ca.get("chain", "")
        mentions = ca.get("mentionCount", "")

        lines.append(f"{_esc(str(i))}\\. {_mono(str(addr))}")
        detail = []
        if chain:
            detail.append(f"chain: {_esc(str(chain))}")
        if mentions:
            detail.append(f"mentions: {_esc(str(mentions))}")
        if detail:
            sep = " \\| "
            lines.append(f"   {sep.join(detail)}")
    return "\n".join(lines)


# -- Command Handlers --

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    help_text = (
        f"{_bold('Elfa Intel Bot')}\n"
        f"Crypto social intelligence at your fingertips\\.\n\n"
        f"{_bold('Commands:')}\n"
        f"/trending \\[tf\\] — Trending tokens\n"
        f"/mentions TICKER \\[tf\\] — Top mentions\n"
        f"/search KEYWORDS \\[tf\\] — Keyword search\n"
        f"/account USERNAME — Account stats\n"
        f"/summary KEYWORDS \\[tf\\] — Event summary \\(5 cr\\)\n"
        f"/narratives \\[tf\\] — Trending narratives \\(5 cr\\)\n"
        f"/news TICKER \\[tf\\] — Token news\n"
        f"/cas \\[tf\\] — Trending contract addresses\n"
        f"/briefing \\[tf\\] — Full market briefing\n"
        f"/research TICKER \\[tf\\] — Token research\n"
        f"/chat MESSAGE — Chat with Elfa AI\n"
        f"/ping — API health check\n\n"
        f"{_bold('Timeframes:')}\n"
        f"`15m` `30m` `1h` `4h` `8h` `12h` `24h` `3d` `7d`\n\n"
        f"Tip: type a command without a timeframe to get buttons\\!"
    )
    await _send(update, help_text)


async def cmd_ping(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        elfa.ping()
        await update.message.reply_text("API Status: Online")
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_trending(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    logger.info("cmd_trending called, args=%s", args)
    tf, _ = _extract_tf(args)
    if not args:
        await update.message.reply_text(
            "Pick a timeframe for trending tokens:",
            reply_markup=_tf_keyboard("trending"),
        )
        return
    try:
        await update.message.reply_text("Fetching trending tokens...")
        logger.info("Calling elfa.trending_tokens(%s)", tf)
        data = elfa.trending_tokens(tf)
        logger.info("Got data, formatting...")
        msg = _fmt_tokens(data, tf)
        logger.info("Formatted, sending (len=%d)...", len(msg))
        await _send_long(update, msg)
        logger.info("Sent successfully")
    except Exception as e:
        logger.error("cmd_trending error: %s", traceback.format_exc())
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_mentions(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, remaining = _extract_tf(args)
    ticker = remaining[0] if remaining else None
    if not ticker:
        await update.message.reply_text("Usage: /mentions TICKER [timeframe]\nExample: /mentions BTC 4h")
        return
    if len(args) == 1:
        await update.message.reply_text(
            f"Pick a timeframe for {ticker.upper()} mentions:",
            reply_markup=_tf_keyboard("mentions", ticker),
        )
        return
    try:
        await update.message.reply_text(f"Fetching top mentions for {ticker.upper()}...")
        data = elfa.top_mentions(ticker, tf)
        await _send_long(update, _fmt_mentions(data, ticker, tf))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_search(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, remaining = _extract_tf(args)
    keywords = " ".join(remaining) if remaining else None
    if not keywords:
        await update.message.reply_text("Usage: /search KEYWORDS [timeframe]\nExample: /search solana,defi 1h")
        return
    if not any(a.lower() in TIMEFRAMES for a in args):
        await update.message.reply_text(
            f'Pick a timeframe for "{keywords}":',
            reply_markup=_tf_keyboard("search", keywords),
        )
        return
    try:
        await update.message.reply_text(f'Searching "{keywords}"...')
        data = elfa.keyword_mentions(keywords, tf)
        await _send_long(update, _fmt_search(data, keywords, tf))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    if not args:
        await update.message.reply_text("Usage: /account USERNAME\nExample: /account VitalikButerin")
        return
    username = args[0].lstrip("@")
    try:
        await update.message.reply_text(f"Fetching stats for @{username}...")
        data = elfa.account_smart_stats(username)
        await _send_long(update, _fmt_account(data, username))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_summary(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, remaining = _extract_tf(args)
    keywords = " ".join(remaining) if remaining else None
    if not keywords:
        await update.message.reply_text("Usage: /summary KEYWORDS [timeframe]\nExample: /summary ethereum 4h\n(Costs 5 credits)")
        return
    if not any(a.lower() in TIMEFRAMES for a in args):
        await update.message.reply_text(
            f'Pick a timeframe for "{keywords}" summary (5 credits):',
            reply_markup=_tf_keyboard("summary", keywords),
        )
        return
    try:
        await update.message.reply_text(f'Generating summary for "{keywords}"...')
        data = elfa.event_summary(keywords, tf)
        await _send_long(update, _fmt_summary(data, keywords, tf))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_narratives(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, _ = _extract_tf(args)
    if not args:
        await update.message.reply_text(
            "Pick a timeframe for trending narratives (5 credits):",
            reply_markup=_tf_keyboard("narratives"),
        )
        return
    try:
        await update.message.reply_text("Fetching trending narratives...")
        data = elfa.trending_narratives(tf)
        await _send_long(update, _fmt_narratives(data, tf))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_news(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, remaining = _extract_tf(args)
    ticker = remaining[0] if remaining else None
    if not ticker:
        await update.message.reply_text("Usage: /news TICKER [timeframe]\nExample: /news ETH 1h")
        return
    if len(args) == 1:
        await update.message.reply_text(
            f"Pick a timeframe for {ticker.upper()} news:",
            reply_markup=_tf_keyboard("news", ticker),
        )
        return
    try:
        await update.message.reply_text(f"Fetching news for {ticker.upper()}...")
        data = elfa.token_news(ticker, tf)
        await _send_long(update, _fmt_news(data, ticker, tf))
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_cas(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, _ = _extract_tf(args)
    if not args:
        await update.message.reply_text(
            "Pick a timeframe for trending contract addresses:",
            reply_markup=_tf_keyboard("cas"),
        )
        return
    try:
        await update.message.reply_text("Fetching trending contract addresses...")
        tw = elfa.trending_cas_twitter(tf)
        tg = elfa.trending_cas_telegram(tf)
        msg = _fmt_cas(tw, "Twitter/X", tf) + "\n\n" + _fmt_cas(tg, "Telegram", tf)
        await _send_long(update, msg)
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_briefing(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, _ = _extract_tf(args)
    if not args:
        await update.message.reply_text(
            "Pick a timeframe for your market briefing:",
            reply_markup=_tf_keyboard("briefing"),
        )
        return
    try:
        await update.message.reply_text(f"Generating market briefing ({tf})... this may take a moment.")
        tokens = elfa.trending_tokens(tf)
        cas_tw = elfa.trending_cas_twitter(tf)
        cas_tg = elfa.trending_cas_telegram(tf)
        msg = (
            _fmt_tokens(tokens, tf)
            + "\n\n"
            + _fmt_cas(cas_tw, "Twitter/X", tf)
            + "\n\n"
            + _fmt_cas(cas_tg, "Telegram", tf)
        )
        await _send_long(update, msg)
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_research(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    tf, remaining = _extract_tf(args)
    ticker = remaining[0] if remaining else None
    if not ticker:
        await update.message.reply_text("Usage: /research TICKER [timeframe]\nExample: /research SOL 4h")
        return
    if len(args) == 1:
        await update.message.reply_text(
            f"Pick a timeframe to research {ticker.upper()}:",
            reply_markup=_tf_keyboard("research", ticker),
        )
        return
    try:
        await update.message.reply_text(f"Researching {ticker.upper()} ({tf})...")
        mentions_data = elfa.top_mentions(ticker, tf, limit=10)
        news_data = elfa.token_news(ticker, tf, limit=5)
        msg = _fmt_mentions(mentions_data, ticker, tf) + "\n\n" + _fmt_news(news_data, ticker, tf)
        await _send_long(update, msg)
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


async def cmd_chat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = _parse_args(update.message.text)
    if not args:
        await update.message.reply_text('Usage: /chat MESSAGE\nExample: /chat What\'s happening with SOL?')
        return
    message = " ".join(args)
    try:
        await update.message.reply_text("Thinking...")
        data = elfa.chat(message)
        result = data.get("data", data) if isinstance(data, dict) else data
        reply = (
            result.get("response") or result.get("message") or result.get("text")
            if isinstance(result, dict) else str(result)
        )
        sid = result.get("sessionId", "") if isinstance(result, dict) else ""
        text = f"{_bold('Elfa AI')}\n\n{_esc(str(reply))}"
        if sid:
            text += f"\n\nsession: {_mono(str(sid))}"
        await _send_long(update, text)
    except Exception as e:
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


# -- Callback Query Handler (inline button taps) --

async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    parts = query.data.split("|")
    command = parts[0]
    tf = parts[1] if len(parts) > 1 else DEFAULT_TF
    extra = parts[2] if len(parts) > 2 else ""

    try:
        await query.message.reply_text(f"Loading ({tf})...")

        if command == "trending":
            data = elfa.trending_tokens(tf)
            await _send_long(update, _fmt_tokens(data, tf))

        elif command == "mentions":
            data = elfa.top_mentions(extra, tf)
            await _send_long(update, _fmt_mentions(data, extra, tf))

        elif command == "search":
            data = elfa.keyword_mentions(extra, tf)
            await _send_long(update, _fmt_search(data, extra, tf))

        elif command == "summary":
            data = elfa.event_summary(extra, tf)
            await _send_long(update, _fmt_summary(data, extra, tf))

        elif command == "narratives":
            data = elfa.trending_narratives(tf)
            await _send_long(update, _fmt_narratives(data, tf))

        elif command == "news":
            data = elfa.token_news(extra, tf)
            await _send_long(update, _fmt_news(data, extra, tf))

        elif command == "cas":
            tw = elfa.trending_cas_twitter(tf)
            tg = elfa.trending_cas_telegram(tf)
            msg = _fmt_cas(tw, "Twitter/X", tf) + "\n\n" + _fmt_cas(tg, "Telegram", tf)
            await _send_long(update, msg)

        elif command == "briefing":
            tokens = elfa.trending_tokens(tf)
            cas_tw = elfa.trending_cas_twitter(tf)
            cas_tg = elfa.trending_cas_telegram(tf)
            msg = (
                _fmt_tokens(tokens, tf)
                + "\n\n"
                + _fmt_cas(cas_tw, "Twitter/X", tf)
                + "\n\n"
                + _fmt_cas(cas_tg, "Telegram", tf)
            )
            await _send_long(update, msg)

        elif command == "research":
            mentions_data = elfa.top_mentions(extra, tf, limit=10)
            news_data = elfa.token_news(extra, tf, limit=5)
            msg = _fmt_mentions(mentions_data, extra, tf) + "\n\n" + _fmt_news(news_data, extra, tf)
            await _send_long(update, msg)

    except Exception as e:
        logger.error(traceback.format_exc())
        await _send(update, f"{_bold('Error')}: {_esc(str(e))}")


# -- Error handler --

async def error_handler(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    logger.error("Exception while handling update:", exc_info=ctx.error)


# -- Main --

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("trending", cmd_trending))
    app.add_handler(CommandHandler("mentions", cmd_mentions))
    app.add_handler(CommandHandler("search", cmd_search))
    app.add_handler(CommandHandler("account", cmd_account))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(CommandHandler("narratives", cmd_narratives))
    app.add_handler(CommandHandler("news", cmd_news))
    app.add_handler(CommandHandler("cas", cmd_cas))
    app.add_handler(CommandHandler("briefing", cmd_briefing))
    app.add_handler(CommandHandler("research", cmd_research))
    app.add_handler(CommandHandler("chat", cmd_chat))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_error_handler(error_handler)

    logger.info("Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

