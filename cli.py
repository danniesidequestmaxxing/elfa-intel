#!/usr/bin/env python3
"""
Elfa Intel CLI — query the Elfa AI API from the command line.

Usage:
    python cli.py trending [--tf 4h]
    python cli.py mentions BTC [--tf 1h]
    python cli.py search "solana defi" [--tf 24h]
    python cli.py account VitalikButerin
    python cli.py summary "ethereum merge" [--tf 4h]
    python cli.py narratives [--tf 24h]
    python cli.py news ETH [--tf 1h]
    python cli.py cas [--tf 24h]
    python cli.py chat "What's happening with SOL?"
    python cli.py ping
"""

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

import elfa_client as elfa

console = Console()

TF_HELP = f"Timeframe. Choices: {', '.join(elfa.VALID_TIMEFRAMES)}"


def _print_tweets(items, title):
    if not items:
        console.print(f"[yellow]No results for {title}[/yellow]")
        return
    table = Table(title=title, show_lines=True)
    table.add_column("#", style="dim", width=3)
    table.add_column("Account", style="cyan")
    table.add_column("Stats", style="green")
    table.add_column("Date", style="dim")
    table.add_column("Link", style="blue")

    for i, m in enumerate(items[:15], 1):
        if not isinstance(m, dict):
            continue
        acc = m.get("account", {})
        username = acc.get("username", "") if isinstance(acc, dict) else ""
        if not username:
            link_str = m.get("link", "")
            parts = link_str.split("x.com/")
            if len(parts) > 1:
                username = parts[1].split("/")[0]
        username = username or "unknown"
        likes = m.get("likeCount", 0)
        reposts = m.get("repostCount", 0)
        views = m.get("viewCount", 0)
        date = str(m.get("mentionedAt", ""))[:16]
        link = m.get("link", "")
        table.add_row(
            str(i),
            f"@{username}",
            f"L:{likes} R:{reposts} V:{views}",
            date,
            link,
        )
    console.print(table)


@click.group()
def cli():
    """Elfa Intel CLI — crypto social intelligence from the terminal."""
    pass


@cli.command()
def ping():
    """Check API health."""
    try:
        data = elfa.ping()
        console.print(f"[green]API Status:[/green] {data}")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.option("--tf", default="24h", help=TF_HELP)
def trending(tf):
    """Show trending tokens."""
    try:
        data = elfa.trending_tokens(tf)
        inner = data.get("data", {})
        tokens = inner.get("data", []) if isinstance(inner, dict) else inner

        table = Table(title=f"Trending Tokens ({tf})", show_lines=True)
        table.add_column("#", style="dim", width=3)
        table.add_column("Token", style="cyan bold")
        table.add_column("Mentions", style="green", justify="right")
        table.add_column("Previous", style="dim", justify="right")
        table.add_column("Change", justify="right")

        for i, t in enumerate(tokens[:20], 1):
            if not isinstance(t, dict):
                continue
            sym = t.get("token", "?").upper()
            count = str(t.get("current_count", ""))
            prev = str(t.get("previous_count", ""))
            change = t.get("change_percent")
            change_str = ""
            if change is not None:
                color = "green" if change >= 0 else "red"
                sign = "+" if change >= 0 else ""
                change_str = f"[{color}]{sign}{round(change, 1)}%[/{color}]"
            table.add_row(str(i), sym, count, prev, change_str)

        console.print(table)
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("ticker")
@click.option("--tf", default="24h", help=TF_HELP)
@click.option("--limit", default=10, help="Number of results")
def mentions(ticker, tf, limit):
    """Show top mentions for a TICKER."""
    try:
        data = elfa.top_mentions(ticker, tf, limit)
        items = data.get("data", []) if isinstance(data, dict) else []
        _print_tweets(items, f"Top Mentions: {ticker.upper()} ({tf})")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("keywords")
@click.option("--tf", default="24h", help=TF_HELP)
@click.option("--limit", default=20, help="Number of results")
def search(keywords, tf, limit):
    """Search mentions by KEYWORDS."""
    try:
        data = elfa.keyword_mentions(keywords, tf, limit)
        items = data.get("data", []) if isinstance(data, dict) else []
        _print_tweets(items, f"Search: {keywords} ({tf})")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("username")
def account(username):
    """Show smart stats for a USERNAME."""
    try:
        username = username.lstrip("@")
        data = elfa.account_smart_stats(username)
        info = data.get("data", {}) if isinstance(data, dict) else {}

        if not info:
            console.print(f"[yellow]No data for @{username}[/yellow]")
            return

        text = Text()
        labels = {
            "followerCount": "Followers",
            "smartFollowerCount": "Smart Followers",
            "smartFollowingCount": "Smart Following",
            "averageEngagement": "Avg Engagement",
            "averageReach": "Avg Reach",
        }
        for key, label in labels.items():
            val = info.get(key)
            if val is not None:
                if isinstance(val, float):
                    val = round(val, 4)
                text.append(f"{label}: ", style="bold")
                text.append(f"{val}\n")

        console.print(Panel(text, title=f"@{username}", border_style="cyan"))
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("keywords")
@click.option("--tf", default="24h", help=TF_HELP)
def summary(keywords, tf):
    """AI event summary for KEYWORDS (5 credits)."""
    try:
        data = elfa.event_summary(keywords, tf)
        items = data.get("data", []) if isinstance(data, dict) else []

        if not items:
            console.print("[yellow]No summary available.[/yellow]")
            return

        for entry in (items if isinstance(items, list) else [items]):
            if isinstance(entry, dict):
                s = entry.get("summary", "")
                links = entry.get("sourceLinks", [])
                console.print(Panel(s, title=f"Summary: {keywords} ({tf})", border_style="green"))
                if links:
                    for link in links[:5]:
                        console.print(f"  [blue]{link}[/blue]")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.option("--tf", default="24h", help=TF_HELP)
def narratives(tf):
    """Show trending narratives (5 credits)."""
    try:
        data = elfa.trending_narratives(tf)
        inner = data.get("data", {}) if isinstance(data, dict) else {}
        items = inner.get("trending_narratives", []) if isinstance(inner, dict) else []

        if not items:
            console.print("[yellow]No narratives found.[/yellow]")
            return

        for i, n in enumerate(items[:15], 1):
            if not isinstance(n, dict):
                continue
            narrative = n.get("narrative", "")
            source_links = n.get("source_links", [])
            console.print(f"\n[bold cyan]{i}.[/bold cyan] {narrative}")
            for link in source_links[:3]:
                console.print(f"   [blue]{link}[/blue]")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("ticker")
@click.option("--tf", default="24h", help=TF_HELP)
@click.option("--limit", default=10, help="Number of results")
def news(ticker, tf, limit):
    """Show token news for TICKER."""
    try:
        data = elfa.token_news(ticker, tf, limit)
        items = data.get("data", []) if isinstance(data, dict) else []
        _print_tweets(items, f"News: {ticker.upper()} ({tf})")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.option("--tf", default="24h", help=TF_HELP)
def cas(tf):
    """Show trending contract addresses."""
    try:
        tw = elfa.trending_cas_twitter(tf)
        tg = elfa.trending_cas_telegram(tf)

        for platform, data in [("Twitter/X", tw), ("Telegram", tg)]:
            inner = data.get("data", {}) if isinstance(data, dict) else {}
            items = inner.get("data", []) if isinstance(inner, dict) else []
            if not items:
                console.print(f"[yellow]No CAs for {platform}[/yellow]")
                continue

            table = Table(title=f"Trending CAs — {platform} ({tf})", show_lines=True)
            table.add_column("#", style="dim", width=3)
            table.add_column("Contract Address", style="cyan")
            table.add_column("Chain", style="green")
            table.add_column("Mentions", style="yellow", justify="right")

            for i, ca in enumerate(items[:15], 1):
                if not isinstance(ca, dict):
                    continue
                table.add_row(
                    str(i),
                    ca.get("contractAddress", "?"),
                    ca.get("chain", ""),
                    str(ca.get("mentionCount", "")),
                )
            console.print(table)
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


@cli.command()
@click.argument("message", nargs=-1, required=True)
def chat(message):
    """Chat with Elfa AI."""
    try:
        msg = " ".join(message)
        data = elfa.chat(msg)
        result = data.get("data", data) if isinstance(data, dict) else data
        reply = (
            result.get("response") or result.get("message") or result.get("text")
            if isinstance(result, dict)
            else str(result)
        )
        sid = result.get("sessionId", "") if isinstance(result, dict) else ""
        console.print(Panel(str(reply), title="Elfa AI", border_style="green"))
        if sid:
            console.print(f"[dim]Session: {sid}[/dim]")
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


if __name__ == "__main__":
    cli()

