import logging
from dataclasses import dataclass, field

import anthropic

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert code reviewer. Analyze the provided pull request diff and give a thorough, constructive review.

Your review must return a JSON object with this exact structure:
{
  "summary": "Overall assessment of the PR (2-4 sentences)",
  "verdict": "APPROVE | REQUEST_CHANGES | COMMENT",
  "inline_comments": [
    {
      "file": "path/to/file.py",
      "line": 42,
      "comment": "Specific issue or suggestion for this line"
    }
  ],
  "general_comments": [
    "High-level observation or suggestion not tied to a specific line"
  ]
}

Focus on:
- Bugs, logic errors, and security vulnerabilities
- Performance issues
- Code style and readability
- Missing error handling
- Test coverage gaps

Be constructive and specific. Limit inline_comments to the most important issues (max 10).
Return only valid JSON, no markdown code fences."""


@dataclass
class ReviewResult:
    summary: str
    verdict: str
    inline_comments: list[dict] = field(default_factory=list)
    general_comments: list[str] = field(default_factory=list)


class CodeReviewer:
    def __init__(self, api_key: str, max_diff_lines: int = 2000):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.max_diff_lines = max_diff_lines

    def _truncate_diff(self, diff: str) -> str:
        lines = diff.splitlines()
        if len(lines) <= self.max_diff_lines:
            return diff
        truncated = lines[: self.max_diff_lines]
        truncated.append(f"\n... [diff truncated: {len(lines) - self.max_diff_lines} more lines]")
        return "\n".join(truncated)

    def review(self, pr_title: str, pr_description: str, diff: str) -> ReviewResult:
        diff = self._truncate_diff(diff)

        user_message = f"""PR Title: {pr_title}

PR Description:
{pr_description or '(no description provided)'}

Diff:
```diff
{diff}
```

Please review this pull request."""

        response = self.client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": user_message}],
        )

        raw = response.content[0].text.strip()
        logger.debug("Raw review response: %s", raw[:200])

        import json

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # Fallback: extract JSON if model wrapped it in markdown fences
            import re
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                data = json.loads(match.group())
            else:
                raise ValueError(f"Could not parse review JSON: {raw[:300]}")

        return ReviewResult(
            summary=data.get("summary", ""),
            verdict=data.get("verdict", "COMMENT"),
            inline_comments=data.get("inline_comments", []),
            general_comments=data.get("general_comments", []),
        )
