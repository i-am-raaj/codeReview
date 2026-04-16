import hashlib
import hmac
import logging
import os

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request

from bitbucket_client import BitbucketClient
from config import load_config
from reviewer import CodeReviewer

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Bitbucket Auto Code Reviewer")

try:
    cfg = load_config()
    bitbucket = BitbucketClient(cfg.bitbucket_workspace, cfg.bitbucket_username, cfg.bitbucket_app_password)
    reviewer = CodeReviewer(cfg.anthropic_api_key, cfg.max_diff_lines)
    logger.info("Configuration loaded successfully")
except EnvironmentError as e:
    logger.error("Startup error: %s", e)
    raise


def _verify_webhook_signature(body: bytes, signature: str) -> bool:
    """Bitbucket sends X-Hub-Signature as sha256=<hex>."""
    if not signature:
        return False
    try:
        algo, provided = signature.split("=", 1)
    except ValueError:
        return False
    expected = hmac.new(cfg.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def _format_review_comment(result) -> str:
    verdict_emoji = {"APPROVE": "✅", "REQUEST_CHANGES": "❌", "COMMENT": "💬"}.get(result.verdict, "💬")
    lines = [
        f"## {verdict_emoji} Automated Code Review — {result.verdict}",
        "",
        f"**Summary:** {result.summary}",
    ]
    if result.general_comments:
        lines += ["", "### General Observations"]
        for comment in result.general_comments:
            lines.append(f"- {comment}")
    lines += ["", "---", "*Review powered by Claude AI*"]
    return "\n".join(lines)


def _process_pr(repo_slug: str, pr_id: int) -> None:
    logger.info("Processing PR #%d in %s", pr_id, repo_slug)
    try:
        pr = bitbucket.get_pr_info(repo_slug, pr_id)
        diff = bitbucket.get_pr_diff(repo_slug, pr_id)

        if not diff.strip():
            logger.info("PR #%d has no diff, skipping", pr_id)
            return

        result = reviewer.review(pr.title, pr.description, diff)
        logger.info("Review complete — verdict: %s, inline: %d", result.verdict, len(result.inline_comments))

        # Post inline comments first
        for ic in result.inline_comments:
            try:
                bitbucket.post_inline_comment(
                    repo_slug=repo_slug,
                    pr_id=pr_id,
                    body=ic["comment"],
                    file_path=ic["file"],
                    line=ic["line"],
                )
            except Exception as e:
                # Inline comment line may not exist in context; fall back silently
                logger.warning("Inline comment failed (%s:%s): %s", ic["file"], ic["line"], e)

        # Post summary comment
        summary_body = _format_review_comment(result)
        bitbucket.post_pr_comment(repo_slug, pr_id, summary_body)

    except Exception:
        logger.exception("Failed to process PR #%d", pr_id)


@app.post("/webhook")
async def webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature: str = Header(default=""),
    x_event_key: str = Header(default=""),
):
    body = await request.body()

    if cfg.webhook_secret and not _verify_webhook_signature(body, x_hub_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    # Only handle PR creation and updates
    if x_event_key not in ("pullrequest:created", "pullrequest:updated"):
        return {"status": "ignored", "event": x_event_key}

    payload = await request.json()
    pr_data = payload.get("pullrequest", {})
    pr_id = pr_data.get("id")
    repo_slug = payload.get("repository", {}).get("slug")

    if not pr_id or not repo_slug:
        raise HTTPException(status_code=400, detail="Missing PR id or repo slug in payload")

    background_tasks.add_task(_process_pr, repo_slug, pr_id)
    logger.info("Queued review for PR #%d in %s", pr_id, repo_slug)
    return {"status": "queued", "pr_id": pr_id, "repo": repo_slug}


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=False)
