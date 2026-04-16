import logging
from dataclasses import dataclass
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

BITBUCKET_API = "https://api.bitbucket.org/2.0"


@dataclass
class PRInfo:
    id: int
    title: str
    description: str
    source_branch: str
    destination_branch: str
    author: str
    repo_slug: str
    workspace: str


@dataclass
class FileDiff:
    path: str
    status: str  # added, modified, removed
    diff: str


class BitbucketClient:
    def __init__(self, workspace: str, username: str, app_password: str):
        self.workspace = workspace
        self.auth = (username, app_password)

    def _get(self, url: str, **kwargs) -> httpx.Response:
        resp = httpx.get(url, auth=self.auth, timeout=30, **kwargs)
        resp.raise_for_status()
        return resp

    def _post(self, url: str, json: dict) -> httpx.Response:
        resp = httpx.post(url, auth=self.auth, json=json, timeout=30)
        resp.raise_for_status()
        return resp

    def get_pr_info(self, repo_slug: str, pr_id: int) -> PRInfo:
        url = f"{BITBUCKET_API}/repositories/{self.workspace}/{repo_slug}/pullrequests/{pr_id}"
        data = self._get(url).json()
        return PRInfo(
            id=pr_id,
            title=data["title"],
            description=data.get("description", ""),
            source_branch=data["source"]["branch"]["name"],
            destination_branch=data["destination"]["branch"]["name"],
            author=data["author"]["display_name"],
            repo_slug=repo_slug,
            workspace=self.workspace,
        )

    def get_pr_diff(self, repo_slug: str, pr_id: int) -> str:
        url = f"{BITBUCKET_API}/repositories/{self.workspace}/{repo_slug}/pullrequests/{pr_id}/diff"
        return self._get(url).text

    def get_changed_files(self, repo_slug: str, pr_id: int) -> list[FileDiff]:
        url = f"{BITBUCKET_API}/repositories/{self.workspace}/{repo_slug}/pullrequests/{pr_id}/diffstat"
        data = self._get(url).json()
        files = []
        for item in data.get("values", []):
            path = item.get("new", {}).get("path") or item.get("old", {}).get("path", "")
            status = item.get("status", "modified")
            files.append(FileDiff(path=path, status=status, diff=""))
        return files

    def post_pr_comment(self, repo_slug: str, pr_id: int, body: str) -> None:
        url = f"{BITBUCKET_API}/repositories/{self.workspace}/{repo_slug}/pullrequests/{pr_id}/comments"
        self._post(url, {"content": {"raw": body}})
        logger.info("Posted general comment on PR #%d", pr_id)

    def post_inline_comment(
        self,
        repo_slug: str,
        pr_id: int,
        body: str,
        file_path: str,
        line: int,
        from_line: Optional[int] = None,
    ) -> None:
        url = f"{BITBUCKET_API}/repositories/{self.workspace}/{repo_slug}/pullrequests/{pr_id}/comments"
        payload: dict = {
            "content": {"raw": body},
            "inline": {
                "path": file_path,
                "to": line,
            },
        }
        if from_line:
            payload["inline"]["from"] = from_line
        self._post(url, payload)
        logger.info("Posted inline comment on %s:%d", file_path, line)
